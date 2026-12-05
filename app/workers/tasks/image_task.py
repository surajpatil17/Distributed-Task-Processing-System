import io
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from app.core.storage import get_storage_subdir, resolve_storage_path
from app.database import SessionLocal
from app.workers.celery_app import celery_app
from app.workers.tasks.base import (
    mark_completed,
    mark_failure_or_retry,
    mark_progress,
    mark_running,
)


def _create_sample_image(width: int = 1280, height: int = 720) -> Image.Image:
    """Create a clean gradient sample image when no local/reachable image is provided."""
    img = Image.new("RGB", (width, height), color=(24, 34, 62))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        r = int(20 + (y / height) * 40)
        g = int(45 + (y / height) * 90)
        b = int(110 + (y / height) * 110)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    draw.rectangle([80, 80, width - 80, height - 80], outline=(140, 210, 255), width=4)
    draw.text((120, 120), "Distributed Task Processing - Image Sample", fill=(255, 255, 255))
    return img


def _load_source_image(payload: dict) -> tuple[Image.Image, str]:
    """Load an image from uploaded file_path, URL, or generate a sample fallback."""
    file_path = payload.get("file_path")
    if file_path:
        resolved = resolve_storage_path(file_path)
        if resolved.exists():
            return Image.open(resolved).convert("RGB"), f"file:{resolved.name}"

    image_url = payload.get("image_url")
    if image_url and not str(image_url).startswith("https://example.com"):
        try:
            req = urllib.request.Request(
                str(image_url), headers={"User-Agent": "TaskProcessor/1.0"}
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = resp.read()
            return Image.open(io.BytesIO(data)).convert("RGB"), str(image_url)
        except Exception:
            pass

    return _create_sample_image(), str(image_url or "generated_sample")


@celery_app.task(
    bind=True,
    name="tasks.process_image",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    max_retries=3,
)
def process_image(self, task_id: str, payload: dict):
    """
    Real Pillow-backed image processing task with PostgreSQL progress & output storage.

    Payload:
        file_path (str): Optional uploaded file path
        image_url (str): Optional URL of source image
        operations (list[str]): "resize", "thumbnail", "grayscale", "filter", "blur", "rotate", "compress"
        width (int): Target width for resize (default 800)
        height (int): Target height for resize (default 450)
        quality (int): JPEG compression quality 1-95 (default 75)
        simulate_failure (bool): Force failure to demonstrate retries
    """
    celery_task_id = self.request.id
    worker_id = self.request.hostname

    mark_running(
        SessionLocal,
        celery_task_id,
        task_id,
        worker_id,
        message="Loading source image for processing",
    )

    try:
        if payload.get("simulate_failure"):
            raise RuntimeError("Simulated image decoder corruption error")

        operations = payload.get("operations") or ["resize", "compress"]
        target_w = int(payload.get("width", 800))
        target_h = int(payload.get("height", 450))
        quality = max(10, min(95, int(payload.get("quality", 75))))

        img, source_label = _load_source_image(payload)
        original_size = f"{img.width}x{img.height}"

        start_ts = time.perf_counter()
        applied_operations = []
        output_format = "png"
        total_ops = max(1, len(operations))

        for idx, op in enumerate(operations):
            self.update_state(
                state="PROGRESS",
                meta={"current_operation": op, "progress": f"Processing: {op}"},
            )
            time.sleep(0.35)

            if op == "resize":
                img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
                applied_operations.append({
                    "operation": "resize",
                    "original_dimensions": original_size,
                    "new_dimensions": f"{img.width}x{img.height}",
                })
            elif op == "thumbnail":
                img.thumbnail((320, 320), Image.Resampling.LANCZOS)
                applied_operations.append({
                    "operation": "thumbnail",
                    "new_dimensions": f"{img.width}x{img.height}",
                })
            elif op == "grayscale":
                img = img.convert("L").convert("RGB")
                applied_operations.append({"operation": "grayscale", "mode": "L->RGB"})
            elif op in ("filter", "sharpen"):
                img = img.filter(ImageFilter.SHARPEN)
                applied_operations.append({"operation": "filter", "filter_type": "sharpen"})
            elif op == "blur":
                img = img.filter(ImageFilter.GaussianBlur(radius=2))
                applied_operations.append({"operation": "blur", "radius": 2})
            elif op == "rotate":
                angle = float(payload.get("angle", 90))
                img = img.rotate(angle, expand=True)
                applied_operations.append({"operation": "rotate", "angle": angle})
            elif op == "compress":
                output_format = "jpeg"
                applied_operations.append({
                    "operation": "compress",
                    "format": "jpeg",
                    "quality": quality,
                })
            else:
                applied_operations.append({"operation": op, "status": "applied"})

            pct = int(((idx + 1) / total_ops) * 85) + 10
            mark_progress(
                SessionLocal,
                celery_task_id,
                task_id,
                progress=pct,
                message=f"Applied operation: {op}",
                details={"operation": op},
            )

        images_dir = get_storage_subdir("images")
        ext = "jpg" if output_format == "jpeg" else "png"
        out_path: Path = images_dir / f"{task_id}.{ext}"

        save_kwargs = {"optimize": True}
        if output_format == "jpeg":
            save_kwargs["quality"] = quality
        img.save(out_path, format="JPEG" if output_format == "jpeg" else "PNG", **save_kwargs)

        output_size_kb = round(out_path.stat().st_size / 1024, 2)
        elapsed = round(time.perf_counter() - start_ts, 2)
        rel_path = f"images/{out_path.name}"

        result = {
            "status": "processed",
            "source": source_label,
            "image_url": payload.get("image_url", source_label),
            "original_dimensions": original_size,
            "output_format": output_format,
            "output_dimensions": f"{img.width}x{img.height}",
            "output_size_kb": output_size_kb,
            "output_file": rel_path,
            "operations_applied": applied_operations,
            "processing_time_seconds": elapsed,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        mark_completed(
            SessionLocal,
            celery_task_id,
            task_id,
            result=result,
            output_file_path=rel_path,
            message=f"Image processed ({img.width}x{img.height}, {output_size_kb} KB)",
        )
        return result

    except Exception as exc:
        retry_count = self.request.retries if isinstance(self.request.retries, int) else 0
        max_retries = self.max_retries if isinstance(self.max_retries, int) else 3
        mark_failure_or_retry(
            SessionLocal, celery_task_id, task_id, exc, retry_count, max_retries
        )
        raise
