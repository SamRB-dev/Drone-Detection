# This is what's happening: Provide an interactive Textual TUI to browse arbitrary image directories, run Faster R-CNN, preview detections, and save annotated images.
from __future__ import annotations

import logging  # Report model, filesystem, and inference errors.
import sys  # Record uncaught application exceptions.
import time  # Measure inference latency.
from pathlib import Path  # Resolve directory and image paths.
from typing import Any  # Type checkpoint metadata.

from rich.console import Group  # Compose multiple rich renderables in one preview.
from rich.text import Text  # Render preview captions as styled terminal text.

import torch  # Load and execute the detector.
import torchvision  # Recreate Faster R-CNN.
from PIL import Image  # Load and save images.
from rich_pixels import Pixels  # Render images in terminal cells.
from textual import work  # Run long operations in background workers.
from textual.app import App, ComposeResult  # Define the Textual application.
from textual.containers import Horizontal, Vertical  # Arrange the interface.
from textual.widgets import Button, DirectoryTree, Footer, Header, Input, Label, Static  # Build the browser and controls.
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor  # Recreate the trained prediction head.
from torchvision.transforms.functional import pil_to_tensor  # Convert PIL images to tensors.
from torchvision.utils import draw_bounding_boxes  # Annotate detections.

# This is what's happening: Define model, browser, and inference defaults.
MODEL_NAME = "FasterRCNN_ResNet50_FPN"  # Match the trained architecture.
NUM_CLASSES = 2  # Background and DRONE.
DRONE_CLASS_ID = 1  # Foreground class index.
CHECKPOINT_CANDIDATES = (Path("model/best_model.pth"), Path("checkpoints/best_model.pth"))  # Support both project layouts.
OUTPUT_DIR = Path("outputs/inference")  # Save annotated output images here.
LOG_DIR = Path("logs")  # Store persistent diagnostic logs.
LOG_FILE = LOG_DIR / "drone_detection_tui.log"  # Keep the latest application log in the project.
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}  # Supported image formats.
PREVIEW_MAX_SIZE = (100, 28)  # Bound terminal preview dimensions to avoid excessive rendering.
DEFAULT_THRESHOLD = 0.30  # Fallback confidence threshold.
LOGGER = logging.getLogger("drone_tui")  # Application logger.


# This is what's happening: Rebuild the detector and load the project's trusted checkpoint.
def load_detector(checkpoint_path: Path, device: torch.device) -> tuple[torch.nn.Module, dict[str, Any]]:
    """Recreate Faster R-CNN and restore this project's checkpoint."""
    if not checkpoint_path.is_file():  # Ensure the checkpoint exists.
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path.resolve()}")  # Explain the missing file.
    LOGGER.info("Loading checkpoint: %s", checkpoint_path.resolve())  # Record checkpoint loading start.
    LOGGER.info("Checkpoint size: %d bytes", checkpoint_path.stat().st_size)  # Record checkpoint size for LFS diagnosis.
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)  # Load the trusted legacy checkpoint format.
    LOGGER.info("Checkpoint deserialized successfully.")  # Record successful deserialization.
    if not isinstance(checkpoint, dict):  # Validate the checkpoint container.
        raise TypeError("Checkpoint must contain a dictionary.")  # Reject unexpected serialization content.
    required = {"model_name", "model_state_dict", "num_classes", "class_names"}  # Define required metadata.
    missing = required.difference(checkpoint)  # Find missing metadata fields.
    if missing:  # Reject incompatible checkpoints.
        raise ValueError(f"Checkpoint missing keys: {sorted(missing)}")  # Report missing keys.
    if checkpoint["model_name"] != MODEL_NAME:  # Validate architecture.
        raise ValueError(f"Expected {MODEL_NAME}; got {checkpoint['model_name']}.")  # Report mismatch.
    if checkpoint["num_classes"] != NUM_CLASSES or checkpoint["class_names"] != ["Background", "DRONE"]:  # Validate class mapping.
        raise ValueError("Checkpoint must contain Background and DRONE classes in that order.")  # Report label mismatch.
    model = torchvision.models.detection.fasterrcnn_resnet50_fpn(weights=None, weights_backbone=None, min_size=int(checkpoint.get("min_image_size", 640)), max_size=int(checkpoint.get("max_image_size", 800)), box_score_thresh=0.0, box_nms_thresh=float(checkpoint.get("nms_threshold", 0.50)))  # Rebuild detector with training dimensions and NMS.
    in_features = model.roi_heads.box_predictor.cls_score.in_features  # Read classifier feature size.
    model.roi_heads.box_predictor = FastRCNNPredictor(in_features, NUM_CLASSES)  # Restore the two-class predictor.
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)  # Load trained parameters.
    LOGGER.info("Model state loaded successfully.")  # Record successful state restoration.
    model.to(device).eval()  # Move model to device and enable inference mode.
    return model, checkpoint  # Return model and metadata.


# This is what's happening: Run inference and return an annotated image plus detection metrics.
def infer_image(model: torch.nn.Module, image_path: Path, device: torch.device, threshold: float) -> tuple[Image.Image, list[dict[str, Any]], float]:
    """Run detection on one image and return the annotated image, detections, and milliseconds."""
    if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:  # Validate the selected image.
        raise ValueError(f"Not a supported image file: {image_path}")  # Report invalid selection.
    LOGGER.info("Opening image for inference: %s", image_path.resolve())  # Record selected image.
    with Image.open(image_path) as source:  # Open source image with a managed file handle.
        image = source.convert("RGB").copy()  # Normalize and detach image pixels.
    tensor = pil_to_tensor(image).float().div(255.0).to(device)  # Convert image to normalized tensor.
    if device.type == "cuda":  # Synchronize before timing GPU inference.
        torch.cuda.synchronize(device)  # Wait for queued GPU operations.
    start_time = time.perf_counter()  # Start latency timer.
    with torch.inference_mode():  # Disable gradient tracking.
        output = model([tensor])[0]  # Run object detection.
    if device.type == "cuda":  # Synchronize after GPU inference.
        torch.cuda.synchronize(device)  # Ensure inference has completed.
    elapsed_ms = (time.perf_counter() - start_time) * 1000.0  # Calculate inference latency.
    raw_labels = output["labels"].reshape(-1)  # Normalize labels to one dimension.
    raw_scores = output["scores"].reshape(-1)  # Normalize scores to one dimension.
    raw_boxes = output["boxes"].reshape(-1, 4)  # Normalize boxes to N x 4.
    LOGGER.info("Raw detector output shapes: labels=%s scores=%s boxes=%s", tuple(output["labels"].shape), tuple(output["scores"].shape), tuple(output["boxes"].shape))  # Record detector tensor shapes.
    if not (raw_labels.numel() == raw_scores.numel() == raw_boxes.shape[0]):  # Validate aligned prediction arrays.
        raise RuntimeError(f"Detector returned misaligned outputs: labels={raw_labels.numel()}, scores={raw_scores.numel()}, boxes={raw_boxes.shape[0]}")  # Report malformed model output.
    effective_threshold = max(0.30, threshold)  # Enforce the minimum display and evaluation confidence of 30%.
    keep = (raw_labels == DRONE_CLASS_ID) & (raw_scores >= effective_threshold)  # Hide predictions below the effective threshold.
    boxes = raw_boxes[keep].detach().cpu()  # Extract selected boxes.
    scores = raw_scores[keep].detach().cpu()  # Extract selected confidence scores.
    box_values = boxes.tolist()  # Convert boxes to native Python lists.
    score_values = scores.tolist()  # Convert scores to native Python floats.
    records = [{"confidence": score, "box": box} for box, score in zip(box_values, score_values)]  # Create display-friendly results.
    if len(boxes):  # Draw annotations when detections exist.
        labels = [f"DRONE {score:.1%}" for score in score_values]  # Format box labels.
        box_colors = ["green" if score >= 0.80 else "yellow" if score >= 0.50 else "red" for score in score_values]  # Map confidence bands to display colors.
        rendered = draw_bounding_boxes(pil_to_tensor(image), boxes, labels=labels, colors=box_colors, width=3)  # Draw confidence-colored boxes.
        annotated = torchvision.transforms.ToPILImage()(rendered)  # Convert annotated tensor back to PIL.
    else:  # Handle no detections.
        annotated = image.copy()  # Preserve original image as output.
    LOGGER.info("Inference complete: %d detections in %.2f ms at threshold %.3f", len(records), elapsed_ms, threshold)  # Record inference result.
    return annotated, records, elapsed_ms  # Return visual and numeric results.


# This is what's happening: Build the interactive terminal application and its directory browser.
class DroneDetectionApp(App[None]):
    """Interactive terminal application for image-based drone detection."""

    CSS = """
    Screen { layout: vertical; }
    #body { height: 1fr; }
    #browser-panel { width: 40%; border: round $accent; padding: 1; }
    #result-panel { width: 60%; border: round $accent; padding: 1; }
    #folder-row { height: 3; }
    #folder-path { width: 1fr; }
    #image-tree { height: 1fr; }
    #preview { height: 1fr; min-height: 12; content-align: center middle; border: solid $secondary; }
    #details { height: 9; overflow-y: auto; }
    #controls { height: 3; }
    #threshold { width: 1fr; }
    Button { margin: 0 1 0 0; }
    """

    BINDINGS = [("q", "quit", "Quit"), ("r", "run_detection", "Run detection")]  # Define keyboard shortcuts.

    def __init__(self) -> None:
        super().__init__()  # Initialize the Textual base application.
        self.project_root = Path.cwd().resolve()  # Remember the project root.
        self.checkpoint_path = self._find_checkpoint()  # Locate the model checkpoint.
        self.browse_root = self.project_root  # Start browsing from the project root.
        self.image_path: Path | None = None  # Track selected source image.
        self.annotated_image: Image.Image | None = None  # Keep latest annotated image in memory.
        self.model: torch.nn.Module | None = None  # Store the loaded detector.
        self.checkpoint: dict[str, Any] = {}  # Store checkpoint metadata.
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")  # Prefer CUDA when available.
        self.threshold = DEFAULT_THRESHOLD  # Set fallback confidence threshold.

    def _find_checkpoint(self) -> Path:
        """Return the first existing checkpoint candidate."""
        for candidate in CHECKPOINT_CANDIDATES:  # Check known checkpoint locations.
            resolved = self.project_root / candidate  # Resolve candidate under project root.
            if resolved.is_file():  # Stop when a checkpoint exists.
                return resolved  # Return the existing checkpoint.
        return self.project_root / CHECKPOINT_CANDIDATES[0]  # Return the primary expected path.

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)  # Display application header and clock.
        with Horizontal(id="body"):  # Create the main two-column layout.
            with Vertical(id="browser-panel"):  # Create image-browser panel.
                yield Label("IMAGE BROWSER — enter any folder path")  # Explain directory navigation.
                with Horizontal(id="folder-row"):  # Place path input and action together.
                    yield Input(value=str(self.browse_root), placeholder="/path/to/images", id="folder-path")  # Accept any accessible directory.
                    yield Button("Open", id="open-folder", variant="primary")  # Change the directory-tree root.
                yield DirectoryTree(str(self.browse_root), id="image-tree")  # Display navigable directory tree.
            with Vertical(id="result-panel"):  # Create inference panel.
                yield Label("DETECTION PREVIEW")  # Label preview area.
                yield Static("Select an image from the directory tree.", id="preview")  # Create image-preview area.
                yield Static(f"Model: loading...\nCheckpoint: {self.checkpoint_path}\nDevice: {self.device}\nDetections: --\nInference: --", id="details")  # Display model and inference status.
                with Horizontal(id="controls"):  # Arrange threshold and action controls.
                    yield Input(value=str(DEFAULT_THRESHOLD), placeholder="Confidence 0-1", id="threshold")  # Allow confidence-threshold input.
                    yield Button("Run detection", id="run", variant="success")  # Trigger inference.
                    yield Button("Save output", id="save", disabled=True)  # Save annotated output.
        yield Footer()  # Display keyboard shortcuts.

    async def on_mount(self) -> None:
        self.load_model()  # Start model loading in a background worker.

    def _set_details(self, content: str) -> None:
        self.query_one("#details", Static).update(content)  # Update details on the UI thread.

    def _set_preview(self, content: Any) -> None:
        self.query_one("#preview", Static).update(content)  # Update preview on the UI thread.

    def _set_image_preview(self, image: Image.Image, caption: str) -> None:
        display_image = image.copy()  # Keep the inference/source image unchanged.
        display_image.thumbnail(PREVIEW_MAX_SIZE, Image.Resampling.LANCZOS)  # Scale preview to fit the terminal panel.
        renderable = Group(Text(caption), Pixels.from_image(display_image))  # Compose caption and actual image renderable.
        self._set_preview(renderable)  # Render the image through Rich instead of stringifying the Pixels object.

    def _set_threshold(self, value: str) -> None:
        self.query_one("#threshold", Input).value = value  # Set the reactive Input value on the UI thread.

    def _set_save_enabled(self, enabled: bool) -> None:
        self.query_one("#save", Button).disabled = not enabled  # Enable or disable saving on the UI thread.

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "open-folder":  # Handle directory-root changes.
            raw_path = self.query_one("#folder-path", Input).value.strip()  # Read the entered directory.
            selected_root = Path(raw_path).expanduser()  # Expand a leading home-directory marker.
            if not selected_root.is_absolute():  # Resolve relative paths from project root.
                selected_root = self.project_root / selected_root  # Make path absolute.
            selected_root = selected_root.resolve()  # Normalize the path.
            LOGGER.info("Directory browse requested: %s", selected_root)  # Record requested directory.
            if not selected_root.is_dir():  # Reject missing paths and regular files.
                self.query_one("#details", Static).update(f"Directory does not exist or is inaccessible:\n{selected_root}")  # Explain invalid folder.
                return  # Keep the existing tree intact.
            old_tree = self.query_one("#image-tree", DirectoryTree)  # Get the current tree.
            await old_tree.remove()  # Remove old tree before mounting a replacement.
            new_tree = DirectoryTree(str(selected_root), id="image-tree")  # Create a tree rooted at selected directory.
            await self.query_one("#browser-panel", Vertical).mount(new_tree)  # Mount the new tree.
            LOGGER.info("Directory browser changed to: %s", selected_root)  # Record successful navigation.
            self.browse_root = selected_root  # Remember the new root.
            self.image_path = None  # Clear previous image selection.
            self.annotated_image = None  # Clear previous detection result.
            self.query_one("#preview", Static).update(f"Browsing: {selected_root}\nSelect an image.")  # Update preview prompt.
            self.query_one("#save", Button).disabled = True  # Disable saving until new inference completes.
        elif event.button.id == "run":  # Handle inference requests.
            self.run_detection()  # Launch inference worker.
        elif event.button.id == "save":  # Handle output-save requests.
            self.save_output()  # Save annotated result.

    def on_directory_tree_file_selected(self, event: DirectoryTree.FileSelected) -> None:
        selected_path = Path(event.path)  # Convert selected path to Path.
        if selected_path.suffix.lower() not in IMAGE_EXTENSIONS:  # Ignore unsupported files.
            self.query_one("#preview", Static).update("Unsupported file. Choose JPG, PNG, BMP, TIFF, or WEBP.")  # Explain supported formats.
            return  # Stop handling this selection.
        try:  # Handle unreadable and damaged images.
            with Image.open(selected_path) as source:  # Open image with a managed file handle.
                preview_image = source.convert("RGB").copy()  # Copy RGB pixels before closing source.
            self.image_path = selected_path  # Store selected image path.
            LOGGER.info("Image selected: %s", selected_path.resolve())  # Record selected image.
            self.annotated_image = None  # Clear previous result.
            self._set_image_preview(preview_image, f"Selected: {selected_path}")  # Render selected image as a Rich renderable.
            self.query_one("#save", Button).disabled = True  # Disable saving until detection completes.
            self.query_one("#details", Static).update(f"Model: {'LOADED' if self.model is not None else 'loading/error'}\nDevice: {self.device}\nSelected: {selected_path.name}\nReady for inference.")  # Show selection state.
        except (OSError, ValueError) as error:  # Catch invalid image data and file access errors.
            self.query_one("#preview", Static).update(f"Could not open image:\n{error}")  # Show image-loading failure.

    @work(thread=True, exclusive=True)
    def load_model(self) -> None:
        """Load the detector without blocking the terminal interface."""
        try:  # Handle checkpoint and model initialization errors.
            model, checkpoint = load_detector(self.checkpoint_path, self.device)  # Reconstruct and load detector.
            self.model = model  # Store ready model.
            self.checkpoint = checkpoint  # Store metadata.
            self.threshold = float(checkpoint.get("confidence_threshold", DEFAULT_THRESHOLD))  # Restore trained threshold.
            status = f"Model: LOADED ({MODEL_NAME})\nCheckpoint: {self.checkpoint_path}\nDevice: {self.device}\nThreshold: {self.threshold:.2f}\nSelect an image and run detection."  # Prepare success status.
            self.call_from_thread(self._set_details, status)  # Update status on UI thread.
            self.call_from_thread(self._set_threshold, str(self.threshold))  # Populate threshold input on UI thread.
        except (FileNotFoundError, TypeError, ValueError, RuntimeError, OSError, EOFError) as error:  # Catch checkpoint and model errors.
            self.call_from_thread(self._set_details, f"MODEL ERROR\n{error}\n\nExpected checkpoint at:\n{self.checkpoint_path}")  # Show actionable diagnostics.
            LOGGER.exception("Model loading failed")  # Preserve traceback in logs.
        except Exception as error:  # Capture unexpected model initialization failures.
            self.call_from_thread(self._set_details, f"UNEXPECTED MODEL ERROR\\n{type(error).__name__}: {error}\\nLog: {LOG_FILE}")  # Show log location and error.
            LOGGER.exception("Unexpected model loading failure")  # Preserve full traceback.

    @work(thread=True, exclusive=True)
    def run_detection(self) -> None:
        """Run inference in a background worker so the TUI remains responsive."""
        selected_image = self.image_path  # Snapshot selection before entering worker.
        if self.model is None:  # Ensure model is ready.
            self.call_from_thread(self._set_details, "Model is not loaded. Check the checkpoint path and model error.")  # Report model state.
            return  # Stop without a model.
        if selected_image is None:  # Ensure an image is selected.
            self.call_from_thread(self._set_details, "Select an image from the directory browser first.")  # Request image selection.
            return  # Stop without an image.
        try:  # Validate threshold and run detection.
            threshold_text = self.call_from_thread(lambda: self.query_one("#threshold", Input).value)  # Read threshold on UI thread.
            threshold = float(threshold_text)  # Convert input to numeric value.
            if not 0.30 <= threshold <= 1.0:  # Validate threshold against the visualization policy.
                raise ValueError("Confidence threshold must be between 0.30 and 1.00.")  # Explain valid range.
            LOGGER.info("Using confidence threshold %.2f; color bands: green >= 0.80, yellow >= 0.50, red >= 0.30", threshold)  # Record visualization policy.
            annotated, detections, elapsed = infer_image(self.model, selected_image, self.device, threshold)  # Execute model inference.
            self.annotated_image = annotated  # Store result for export.
            summary = f"Model: LOADED ({MODEL_NAME})\nDevice: {self.device}\nImage: {selected_image.name}\nDetections: {len(detections)}\nInference: {elapsed:.1f} ms\nThreshold: {threshold:.2f}"  # Format detection summary.
            if detections:  # Include confidence and coordinates when detections exist.
                summary += "\n" + "\n".join(f"{index}. {item['confidence']:.1%} | box={item['box']}" for index, item in enumerate(detections, start=1))  # Add per-object details.
            else:  # Report empty detection set.
                summary += "\nNo DRONE detections above threshold."  # Explain no detections.
            self.call_from_thread(self._set_details, summary)  # Update metrics on UI thread.
            self.call_from_thread(self._set_image_preview, annotated, f"Annotated: {selected_image.name}")  # Render annotated image on UI thread.
            self.call_from_thread(self._set_save_enabled, True)  # Enable result export on UI thread.
        except (ValueError, RuntimeError, OSError) as error:  # Catch inference and input errors.
            self.call_from_thread(self._set_details, f"INFERENCE ERROR\n{error}")  # Display failure on UI thread.
            LOGGER.exception("Inference failed")  # Preserve traceback in logs.
        except Exception as error:  # Capture unexpected inference and UI callback failures.
            self.call_from_thread(self._set_details, f"UNEXPECTED INFERENCE ERROR\\n{type(error).__name__}: {error}\\nLog: {LOG_FILE}")  # Show log location and error.
            LOGGER.exception("Unexpected inference failure")  # Preserve full traceback.

    def save_output(self) -> None:
        if self.annotated_image is None or self.image_path is None:  # Ensure a result exists.
            self.query_one("#details", Static).update("No detection result to save.")  # Report missing result.
            return  # Stop without writing a file.
        output_path = self.project_root / OUTPUT_DIR / f"{self.image_path.stem}_detected.png"  # Build output path.
        output_path.parent.mkdir(parents=True, exist_ok=True)  # Create output directory if needed.
        LOGGER.info("Saving annotated output to: %s", output_path.resolve())  # Record output destination.
        self.annotated_image.save(output_path)  # Save annotated PNG.
        LOGGER.info("Annotated output saved successfully.")  # Record successful save.
        self.query_one("#details", Static).update(f"Saved annotated image:\n{output_path.resolve()}")  # Report saved file.


# This is what's happening: Configure logging and launch the terminal application.
def configure_logging() -> None:
    """Configure console and persistent file logging for troubleshooting."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)  # Create the log directory when absent.
    handlers = [logging.FileHandler(LOG_FILE, mode="a", encoding="utf-8")]  # Keep diagnostic logs out of the visible TUI.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s", handlers=handlers, force=True)  # Configure timestamped diagnostics.
    LOGGER.info("=" * 72)  # Separate application sessions in the log.
    LOGGER.info("Drone Detection TUI starting; Python=%s; Torch=%s; Torchvision=%s", sys.version.split()[0], torch.__version__, torchvision.__version__)  # Record runtime versions.
    LOGGER.info("Working directory: %s", Path.cwd().resolve())  # Record project launch directory.
    LOGGER.info("Selected device: %s", "cuda" if torch.cuda.is_available() else "cpu")  # Record compute device.
    LOGGER.info("Checkpoint candidates: %s", [str(Path.cwd() / path) for path in CHECKPOINT_CANDIDATES])  # Record checkpoint search paths.


def main() -> None:
    """Start the interactive drone-detection TUI."""
    configure_logging()  # Enable console and persistent diagnostics before app initialization.
    try:  # Record fatal startup and runtime exceptions.
        DroneDetectionApp().run()  # Launch the TUI.
    except Exception:  # Preserve unexpected top-level failures.
        LOGGER.exception("Fatal application error")  # Write the full traceback to the log.
        raise  # Keep the original non-zero exit and traceback.
    finally:  # Flush diagnostic output when the app exits.
        logging.shutdown()  # Close log handlers cleanly.


if __name__ == "__main__":  # Run only when executed directly.
    main()  # Start the application.
