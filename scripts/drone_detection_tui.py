# This is what's happening: Provide an interactive Textual TUI to browse images, run the trained detector, preview annotated output, and save results.

import asyncio  # Run inference without blocking Textual's event loop.
import logging  # Report application errors and progress.
from pathlib import Path  # Navigate image directories safely
from typing import Any  # Type checkpoint metadata.

import torch  # Load and execute the detector.
import torchvision  # Recreate Faster R-CNN.
from PIL import Image  # Load and save image files.
from textual import work  # Run long inference tasks in a worker.
from textual.app import App, ComposeResult  # Define the Textual application.
from textual.containers import Horizontal, Vertical  # Arrange the interface.
from textual.widgets import Button, DirectoryTree, Footer, Header, Input, Label, Static  # Build interactive controls and file browser.
from rich_pixels import Pixels  # Render images in terminals using colored text cells.
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor  # Recreate the trained prediction head.
from torchvision.transforms.functional import pil_to_tensor  # Convert PIL images to tensors.
from torchvision.utils import draw_bounding_boxes  # Draw predicted bounding boxes.

MODEL_NAME = "FasterRCNN_ResNet50_FPN"  # Match the trained architecture.
NUM_CLASSES = 2  # Background and DRONE.
DRONE_CLASS_ID = 1  # Foreground class index.
DEFAULT_CHECKPOINT = Path("checkpoints/best_model.pth")  # Default checkpoint relative to project root.
DEFAULT_IMAGE_DIR = Path("datasets")  # Initial directory shown in the browser.
OUTPUT_DIR = Path("outputs/inference")  # Save annotated output images here.
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}  # Supported image formats.
DEFAULT_THRESHOLD = 0.30  # Fallback confidence threshold.
LOGGER = logging.getLogger("drone_tui")  # Application logger.


def load_detector(checkpoint_path: Path, device: torch.device) -> tuple[torch.nn.Module, dict[str, Any]]:
    """Recreate the trained detector and load its checkpoint."""
    if not checkpoint_path.is_file():  # Ensure checkpoint exists.
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path.resolve()}")  # Explain missing checkpoint.
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)  # Load checkpoint safely on CPU.
    required = {"model_name", "model_state_dict", "num_classes", "class_names"}  # Required metadata fields.
    missing = required.difference(checkpoint)  # Find absent fields.
    if missing:  # Reject incompatible checkpoints.
        raise ValueError(f"Checkpoint missing keys: {sorted(missing)}")  # Report missing fields.
    if checkpoint["model_name"] != MODEL_NAME:  # Validate architecture.
        raise ValueError(f"Expected {MODEL_NAME}; got {checkpoint['model_name']}.")  # Report mismatch.
    if checkpoint["num_classes"] != NUM_CLASSES or checkpoint["class_names"] != ["Background", "DRONE"]:  # Validate label mapping.
        raise ValueError("Checkpoint must contain Background and DRONE classes in that order.")  # Report mismatch.
    model = torchvision.models.detection.fasterrcnn_resnet50_fpn(weights=None, weights_backbone=None, min_size=int(checkpoint.get("min_image_size", 640)), max_size=int(checkpoint.get("max_image_size", 800)), box_score_thresh=0.0, box_nms_thresh=float(checkpoint.get("nms_threshold", 0.50)))  # Rebuild the detector with training dimensions and NMS.
    in_features = model.roi_heads.box_predictor.cls_score.in_features  # Read classifier feature size.
    model.roi_heads.box_predictor = FastRCNNPredictor(in_features, NUM_CLASSES)  # Restore the two-class predictor.
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)  # Load trained parameters.
    model.to(device).eval()  # Move to device and enable inference mode.
    return model, checkpoint  # Return model and metadata.


def infer_image(model: torch.nn.Module, image_path: Path, device: torch.device, threshold: float) -> tuple[Image.Image, list[dict[str, float]], float]:
    """Run detection and return annotated image, detection data, and elapsed milliseconds."""
    if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:  # Validate the selected image.
        raise ValueError(f"Not a supported image file: {image_path}")  # Report invalid selection.
    with Image.open(image_path) as source:  # Open image with a managed file handle.
        image = source.convert("RGB")  # Normalize input to RGB.
    tensor = pil_to_tensor(image).float().div(255.0).to(device)  # Convert image to normalized tensor.
    if device.type == "cuda":  # Synchronize before timing GPU inference.
        torch.cuda.synchronize(device)  # Wait for queued GPU operations.
    start = asyncio.get_running_loop().time()  # Start latency timer.
    with torch.inference_mode():  # Disable gradient tracking.
        output = model([tensor])[0]  # Run object detection.
    if device.type == "cuda":  # Synchronize after GPU inference.
        torch.cuda.synchronize(device)  # Ensure inference has completed.
    elapsed_ms = (asyncio.get_running_loop().time() - start) * 1000.0  # Calculate inference latency.
    keep = (output["labels"] == DRONE_CLASS_ID) & (output["scores"] >= threshold)  # Filter DRONE predictions by confidence.
    boxes = output["boxes"][keep].detach().cpu()  # Extract selected boxes.
    scores = output["scores"][keep].detach().cpu()  # Extract selected scores.
    records = [{"confidence": float(score), "box": [float(value) for value in box]} for box, score in zip(scores, boxes)]  # Create display-friendly results.
    if len(boxes):  # Draw annotations if detections exist.
        labels = [f"DRONE {score:.1%}" for score in scores.tolist()]  # Format box labels.
        rendered = draw_bounding_boxes(pil_to_tensor(image), boxes, labels=labels, colors="red", width=3)  # Draw boxes on the original image.
        annotated = torchvision.transforms.ToPILImage()(rendered)  # Convert annotated tensor back to PIL.
    else:  # Handle no detections.
        annotated = image.copy()  # Keep original image as output.
    return annotated, records, elapsed_ms  # Return visual and numeric results.


class DroneDetectionApp(App[None]):
    """Interactive terminal application for image-based drone detection."""

    CSS = """
    Screen { layout: vertical; }
    #body { height: 1fr; }
    #browser-panel { width: 38%; border: round $accent; padding: 1; }
    #result-panel { width: 62%; border: round $accent; padding: 1; }
    #preview { height: 1fr; min-height: 12; content-align: center middle; border: solid $secondary; }
    #details { height: 8; }
    #controls { height: auto; }
    #threshold { width: 1fr; }
    Button { margin: 0 1 0 0; }
    """

    BINDINGS = [("q", "quit", "Quit"), ("r", "run_detection", "Run detection")]  # Define keyboard shortcuts.

    def __init__(self) -> None:
        super().__init__()  # Initialize Textual base application.
        self.project_root = Path.cwd()  # Use the directory from which the app was launched.
        self.checkpoint_path = self.project_root / DEFAULT_CHECKPOINT  # Resolve checkpoint path from project root.
        self.image_path: Path | None = None  # Track currently selected image.
        self.annotated_image: Image.Image | None = None  # Keep latest annotated image in memory.
        self.model: torch.nn.Module | None = None  # Store loaded detector.
        self.checkpoint: dict[str, Any] = {}  # Store checkpoint metadata.
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")  # Select CUDA when available.
        self.threshold = DEFAULT_THRESHOLD  # Set fallback threshold.

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)  # Display application header and clock.
        with Horizontal(id="body"):  # Create the main two-column layout.
            with Vertical(id="browser-panel"):  # Create image browser panel.
                yield Label("IMAGE BROWSER")  # Label file browser.
                yield DirectoryTree(str(self.project_root / DEFAULT_IMAGE_DIR), id="image-tree")  # Display navigable directory tree.
            with Vertical(id="result-panel"):  # Create inference panel.
                yield Label("DETECTION PREVIEW")  # Label preview area.
                yield Static("Select an image from the browser.", id="preview")  # Create the image preview area.
                yield Static("Model: loading...\nDevice: pending\nDetections: --\nInference: --", id="details")  # Display model and inference status.
                with Horizontal(id="controls"):  # Arrange threshold and action controls.
                    yield Input(value=str(DEFAULT_THRESHOLD), placeholder="Confidence 0-1", id="threshold")  # Allow confidence threshold input.
                    yield Button("Run detection", id="run", variant="primary")  # Trigger inference.
                    yield Button("Save output", id="save", disabled=True)  # Save annotated output.

        yield Footer()  # Display keyboard shortcuts.

    async def on_mount(self) -> None:
        self.query_one("#details", Static).update(f"Model: loading...\nDevice: {self.device}\nDetections: --\nInference: --")  # Show selected device.
        self.load_model()  # Start the model-loading worker without blocking the UI.

    @work(thread=True, exclusive=True)
    def load_model(self) -> None:
        """Load model weights in a background worker."""
        try:  # Handle expected model-loading failures.
            model, checkpoint = load_detector(self.checkpoint_path, self.device)  # Reconstruct and load detector.
            self.model = model  # Store ready model.
            self.checkpoint = checkpoint  # Store metadata.
            self.threshold = float(checkpoint.get("confidence_threshold", DEFAULT_THRESHOLD))  # Restore checkpoint threshold.
            self.call_from_thread(self.query_one("#details", Static).update, f"Model: LOADED ({MODEL_NAME})\nDevice: {self.device}\nThreshold: {self.threshold:.2f}\nSelect an image to begin.")  # Update UI from worker thread.
            self.call_from_thread(self.query_one("#threshold", Input).set_value, str(self.threshold))  # Populate threshold input.
        except (FileNotFoundError, ValueError, RuntimeError, OSError) as error:  # Catch model and file errors.
            self.call_from_thread(self.query_one("#details", Static).update, f"MODEL ERROR\n{error}")  # Show actionable error.

    def on_directory_tree_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        path = Path(event.path)  # Convert selected path to Path.
        if path.suffix.lower() not in IMAGE_EXTENSIONS:  # Ignore non-image files.
            self.query_one("#preview", Static).update("Select a JPG, JPEG, PNG, or BMP image.")  # Explain supported formats.
            return  # Stop handling unsupported files.
        self.image_path = path  # Store selected image path.
        self.annotated_image = None  # Clear previous inference output.
        self.query_one("#preview", Static).update(f"Selected: {path.name}\n{Pixels.from_image(Image.open(path).convert('RGB').copy())}")  # Render the selected image in the terminal.
        self.query_one("#save", Button).disabled = True  # Disable saving until inference completes.

    @work(thread=True, exclusive=True)
    def run_detection(self) -> None:
        """Run inference in a background worker so the TUI stays responsive."""
        if self.model is None:  # Ensure model is ready.
            self.call_from_thread(self.query_one("#details", Static).update, "Model is not loaded. Check checkpoint path and errors.")  # Report model state.
            return  # Stop without a model.
        if self.image_path is None:  # Ensure an image is selected.
            self.call_from_thread(self.query_one("#details", Static).update, "Select an image from the browser first.")  # Request image selection.
            return  # Stop without an image.
        try:  # Validate threshold and run detection.
            threshold = float(self.call_from_thread(lambda: self.query_one("#threshold", Input).value))  # Read threshold from UI thread.
            if not 0.0 <= threshold <= 1.0:  # Validate threshold range.
                raise ValueError("Confidence threshold must be between 0 and 1.")  # Explain invalid threshold.
            annotated, detections, elapsed = infer_image(self.model, self.image_path, self.device, threshold)  # Execute model inference.
            self.annotated_image = annotated  # Store result for export.
            summary = f"Model: LOADED ({MODEL_NAME})\nDevice: {self.device}\nDetections: {len(detections)}\nInference: {elapsed:.1f} ms\nThreshold: {threshold:.2f}"  # Format detection summary.
            if detections:  # Include confidence and coordinates.
                summary += "\n" + "\n".join(f"{index}. {item['confidence']:.1%} | box={item['box']}" for index, item in enumerate(detections, start=1))  # Add per-object details.
            else:  # Report empty detection set.
                summary += "\nNo DRONE detections above threshold."  # Explain no detections.
            self.call_from_thread(self.query_one("#details", Static).update, summary)  # Update detection summary.
            self.call_from_thread(self.query_one("#preview", Static).update, f"Annotated: {self.image_path.name}\n{Pixels.from_image(annotated)}")  # Render the annotated image in the terminal.
            self.call_from_thread(setattr, self.query_one("#save", Button), "disabled", False)  # Enable result export.
        except (ValueError, RuntimeError, OSError) as error:  # Catch inference and input errors.
            self.call_from_thread(self.query_one("#details", Static).update, f"INFERENCE ERROR\n{error}")  # Display error.

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "run":  # Handle inference button.
            self.run_detection()  # Launch inference worker.
        elif event.button.id == "save":  # Handle export button.
            self.save_output()  # Save annotated result.

    def save_output(self) -> None:
        if self.annotated_image is None or self.image_path is None:  # Ensure an output exists.
            self.query_one("#details", Static).update("No detection result to save.")  # Report missing result.
            return  # Stop without output.
        output_path = self.project_root / OUTPUT_DIR / f"{self.image_path.stem}_detected.png"  # Build output path.
        output_path.parent.mkdir(parents=True, exist_ok=True)  # Create output directory.
        self.annotated_image.save(output_path)  # Save annotated PNG.
        self.query_one("#details", Static).update(f"Saved: {output_path}\nOpen the PNG with your image viewer to inspect bounding boxes.")  # Report saved output.


def main() -> None:
    """Start the Textual drone-detection application."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")  # Configure logging.
    DroneDetectionApp().run()  # Launch the TUI.


if __name__ == "__main__":  # Run the app only as a script.
    main()  # Start application.
