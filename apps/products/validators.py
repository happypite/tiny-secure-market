import hashlib
import warnings
import uuid
from io import BytesIO
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


MAX_IMAGE_SIZE = 3 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
MAX_IMAGES_PER_PRODUCT = 5
MAX_DIMENSION = 1600
ALLOWED_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
DANGEROUS_SUFFIXES = {".svg", ".html", ".htm", ".xml", ".xhtml", ".js", ".php"}

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def normalize_product_image(uploaded_file):
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix in DANGEROUS_SUFFIXES:
        raise ValidationError("위험한 파일 형식은 업로드할 수 없습니다.")
    if uploaded_file.size > MAX_IMAGE_SIZE:
        raise ValidationError("이미지는 3MB 이하만 업로드할 수 있습니다.")

    try:
        uploaded_file.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(uploaded_file) as probe:
                if probe.width * probe.height > MAX_IMAGE_PIXELS:
                    raise ValidationError("이미지 해상도가 너무 큽니다.")
                probe.verify()
        uploaded_file.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(uploaded_file) as source:
                if source.width * source.height > MAX_IMAGE_PIXELS:
                    raise ValidationError("이미지 해상도가 너무 큽니다.")
                if getattr(source, "is_animated", False):
                    raise ValidationError("움직이는 이미지는 허용하지 않습니다.")
                image_format = source.format
                source.load()
                image = source.copy()
    except Image.DecompressionBombWarning:
        raise ValidationError("이미지 해상도가 너무 큽니다.")
    except Image.DecompressionBombError:
        raise ValidationError("이미지 해상도가 너무 큽니다.")
    except (UnidentifiedImageError, OSError):
        raise ValidationError("실제 이미지 파일만 업로드할 수 있습니다.")

    if image_format not in ALLOWED_FORMATS:
        raise ValidationError("JPEG, PNG, WEBP 이미지만 허용합니다.")

    image.thumbnail((MAX_DIMENSION, MAX_DIMENSION))
    output_format = image_format
    extension = ALLOWED_FORMATS[output_format]

    if output_format == "JPEG" and image.mode not in {"RGB", "L"}:
        converted = image.convert("RGB")
        image.close()
        image = converted
    elif output_format in {"PNG", "WEBP"} and image.mode not in {"RGB", "RGBA"}:
        converted = image.convert("RGBA")
        image.close()
        image = converted

    buffer = BytesIO()
    try:
        save_kwargs = {"optimize": True}
        if output_format in {"JPEG", "WEBP"}:
            save_kwargs["quality"] = 85
        image.save(buffer, format=output_format, **save_kwargs)
        data = buffer.getvalue()
    finally:
        image.close()
        buffer.close()
    if len(data) > MAX_IMAGE_SIZE:
        raise ValidationError("처리된 이미지 크기가 너무 큽니다.")
    digest = hashlib.sha256(data).hexdigest()
    safe_name = f"{uuid.uuid4()}.{extension}"
    return ContentFile(data, name=safe_name), digest
