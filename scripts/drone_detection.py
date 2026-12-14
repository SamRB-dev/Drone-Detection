# This is what's happening: Run the trained Faster R-CNN drone detector on one image and save an annotated result.

import argparse  # Parse command-line arguments.
import logging  # Report inference progress and errors.
import time  # Measure model inference latency.
from pathlib import Path  # Handle filesystem paths safely.
from typing import Any  # Describe checkpoint metadata types.

import torch  # Load the model and run inference.
import torchvision  # Access the Faster R-CNN implementation.
from PIL import Image  # Load and save images.
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor  # Recreate the two-class prediction head.
from torchvision.utils import draw_bounding_boxes  # Render predicted boxes on the input image.
from torchvision.transforms.functional import pil_to_tensor  # Convert a PIL image to a tensor.

MODEL_NAME = "FasterRCNN_ResNet50_FPN"  # Match the architecture used during training.
NUM_CLASSES = 2  # Include background and DRONE.
DRONE_CLASS_ID = 1  # Use the trained foreground class index.
DEFAULT_CHECKPOINT = Path("checkpoints/best_model.pth")  # Default checkpoint path relative to the project root.
DEFAULT_CONFIDENCE = 0.30  # Use the checkpoint's original operating threshold when metadata is unavailable.
DEFAULT_OUTPUT_DIR = Path("outputs/inference")  # Store annotated images separately from source images.
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}  # Define accepted input image formats.

LOGGER = logging.getLogger("drone_inference")  # Create the application logger.


def parse_args() -> argparse.Namespace:
    """Parse image, checkpoint, threshold, and output arguments."""
    parser = argparse.ArgumentParser(description="Run Faster R-CNN drone detection on an image.")  # Create the CLI parser.
    parser.add_argument("--image", type=Path, required=True, help="Path to the input image.")  # Require one input image.
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT, help="Path to best_model.pth.")  # Configure model weights.
    parser.add_argument("--output", type=Path, default=None, help="Optional output image path.")  # Allow a custom output path.
    parser.add_argument("--threshold", type=float, default=None, help="Confidence threshold in [0, 1]; defaults to checkpoint metadata.")  # Allow threshold override.
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="auto", help="Inference device.")  # Select CPU or CUDA.
    return parser.parse_args()  # Return validated CLI arguments.


def load_checkpoint(checkpoint_path: Path, device: torch.device) -> tuple[torch.nn.Module, dict[str, Any]]:
    """Rebuild the trained detector and load its state dictionary."""
    if not checkpoint_path.is_file():  # Check that the checkpoint exists.
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path}")  # Fail with the missing path.
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)  # Load tensor weights safely onto CPU.
    required_keys = {"model_name", "model_state_dict", "num_classes", "class_names"}  # Define required checkpoint metadata.
    missing_keys = required_keys.difference(checkpoint)  # Find missing checkpoint fields.
    if missing_keys:  # Validate the checkpoint structure.
        raise ValueError(f"Checkpoint is missing required keys: {sorted(missing_keys)}")  # Report incompatible checkpoint metadata.
    if checkpoint["model_name"] != MODEL_NAME:  # Validate architecture identity.
        raise ValueError(f"Expected {MODEL_NAME}, received {checkpoint['model_name']}.")  # Reject incompatible architecture.
    if checkpoint["num_classes"] != NUM_CLASSES or checkpoint["class_names"] != ["Background", "DRONE"]:  # Validate class mapping.
        raise ValueError("Checkpoint class configuration is not Background/DRONE.")  # Reject incompatible class mapping.
    min_size = int(checkpoint.get("min_image_size", 640))  # Restore the training resize minimum.
    max_size = int(checkpoint.get("max_image_size", 800))  # Restore the training resize maximum.
    nms_threshold = float(checkpoint.get("nms_threshold", 0.50))  # Restore the training NMS threshold.
    model = torchvision.models.detection.fasterrcnn_resnet50_fpn(weights=None, weights_backbone=None, min_size=min_size, max_size=max_size, box_score_thresh=0.0, box_nms_thresh=nms_threshold)  # Recreate the detector without downloading pretrained weights.
    in_features = model.roi_heads.box_predictor.cls_score.in_features  # Read the classifier input dimension.
    model.roi_heads.box_predictor = FastRCNNPredictor(in_features, NUM_CLASSES)  # Recreate the trained two-class prediction head.
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)  # Restore all trained parameters.
    model.to(device)  # Move the model to the selected device.
    model.eval()  # Disable training behavior.
    return model, checkpoint  # Return the ready detector and its metadata.


def run_inference(model: torch.nn.Module, image_path: Path, device: torch.device, threshold: float) -> tuple[Image.Image, list[dict[str, float]] , float]:
    """Run detection and return the annotated image, detections, and latency."""
    if not image_path.is_file():  # Validate the input path.
        raise FileNotFoundError(f"Input image not found: {image_path}")  # Report a missing image.
    if image_path.suffix.lower() not in SUPPORTED_EXTENSIONS:  # Validate the image extension.
        raise ValueError(f"Unsupported image format: {image_path.suffix}")  # Reject unsupported formats.
    with Image.open(image_path) as source_image:  # Open the image with a managed file handle.
        image = source_image.convert("RGB")  # Normalize image mode to RGB.
    image_tensor = pil_to_tensor(image).float().div(255.0).to(device)  # Convert RGB pixels to a float tensor in [0, 1].
    if device.type == "cuda":  # Synchronize CUDA before timing.
        torch.cuda.synchronize(device)  # Ensure prior GPU work is complete.
    start_time = time.perf_counter()  # Start the inference timer.
    with torch.inference_mode():  # Disable autograd for inference.
        prediction = model([image_tensor])[0]  # Run Faster R-CNN on the single image.
    if device.type == "cuda":  # Synchronize CUDA after inference.
        torch.cuda.synchronize(device)  # Ensure inference has completed before stopping the timer.
    inference_ms = (time.perf_counter() - start_time) * 1000.0  # Convert elapsed time to milliseconds.
    keep = (prediction["labels"] == DRONE_CLASS_ID) & (prediction["scores"] >= threshold)  # Keep DRONE detections above the threshold.
    boxes = prediction["boxes"][keep].detach().cpu()  # Extract selected bounding boxes.
    scores = prediction["scores"][keep].detach().cpu()  # Extract selected confidence scores.
    detections = [{"confidence": float(score), "x1": float(box[0]), "y1": float(box[1]), "x2": float(box[2]), "y2": float(box[3])} for box, score in zip(boxes, scores)]  # Convert detections into JSON-friendly values.
    if len(boxes) > 0:  # Annotate only when at least one drone is detected.
        labels = [f"DRONE {score:.1%}" for score in scores.tolist()]  # Format class and confidence labels.
        annotated_tensor = draw_bounding_boxes(pil_to_tensor(image), boxes, labels=labels, colors="red", width=3)  # Draw boxes and labels on the original image.
        annotated_image = torchvision.transforms.ToPILImage()(annotated_tensor)  # Convert the annotated tensor back to PIL.
    else:  # Handle images with no detections above threshold.
        annotated_image = image.copy()  # Preserve the original image as the result.
    return annotated_image, detections, inference_ms  # Return all inference outputs.


def main() -> None:
    """Load the detector, run one image, and save the visualization."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")  # Configure readable console logging.
    args = parse_args()  # Read command-line options.
    if args.threshold is not None and not 0.0 <= args.threshold <= 1.0:  # Validate an explicit threshold.
        raise ValueError("--threshold must be between 0.0 and 1.0.")  # Reject invalid threshold values.
    if args.device == "cuda" and not torch.cuda.is_available():  # Validate an explicit CUDA request.
        raise RuntimeError("CUDA was requested, but torch.cuda.is_available() is False.")  # Explain unavailable CUDA.
    device = torch.device("cuda" if args.device == "cuda" or (args.device == "auto" and torch.cuda.is_available()) else "cpu")  # Select the inference device.
    model, checkpoint = load_checkpoint(args.checkpoint, device)  # Load the trained detector.
    threshold = args.threshold if args.threshold is not None else float(checkpoint.get("confidence_threshold", DEFAULT_CONFIDENCE))  # Use override or checkpoint threshold.
    annotated_image, detections, inference_ms = run_inference(model, args.image, device, threshold)  # Execute image inference.
    output_path = args.output if args.output is not None else DEFAULT_OUTPUT_DIR / f"{args.image.stem}_detected.png"  # Choose the result path.
    output_path.parent.mkdir(parents=True, exist_ok=True)  # Create the output directory if needed.
    annotated_image.save(output_path)  # Save the annotated image.
    LOGGER.info("Architecture: %s", MODEL_NAME)  # Report the detector architecture.
    LOGGER.info("Checkpoint epoch: %s", checkpoint.get("epoch", "unknown"))  # Report checkpoint training epoch.
    LOGGER.info("Device: %s", device)  # Report CPU or CUDA.
    LOGGER.info("Confidence threshold: %.2f", threshold)  # Report the operating threshold.
    LOGGER.info("Inference time: %.2f ms", inference_ms)  # Report model latency.
    LOGGER.info("DRONE detections: %d", len(detections))  # Report the number of retained detections.
    for index, detection in enumerate(detections, start=1):  # Print each detection record.
        LOGGER.info("Detection %d: confidence=%.2f%% box=(%.1f, %.1f, %.1f, %.1f)", index, detection["confidence"] * 100.0, detection["x1"], detection["y1"], detection["x2"], detection["y2"])  # Report confidence and pixel coordinates.
    LOGGER.info("Annotated image saved to: %s", output_path.resolve())  # Report the output location.


if __name__ == "__main__":  # Run only when invoked as a script.
    main()  # Start command-line inference.
