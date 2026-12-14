# This is what's happening: Load the repository's trained Faster R-CNN checkpoint, accept an image through a Windows GUI, and display annotated detections.
from __future__ import annotations  # Enable modern type annotations.
import logging  # Record useful runtime diagnostics.
import tkinter as tk  # Build the desktop GUI.
from pathlib import Path  # Resolve repository and image paths.
from tkinter import filedialog, messagebox, ttk  # Provide native Windows dialogs and widgets.
from typing import Any  # Annotate checkpoint metadata.
import torch  # Load the trained model and run inference.
from PIL import Image, ImageDraw, ImageFont, ImageTk  # Load, annotate, and display images.
from torchvision.models.detection import fasterrcnn_resnet50_fpn  # Recreate the trained detector.
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor  # Recreate the trained two-class head.
from torchvision.transforms.functional import to_tensor  # Convert images into model tensors.

# This is what's happening: Define paths, class IDs, and GUI defaults from the inspected training notebook and checkpoint.
SCRIPT_DIR = Path(__file__).resolve().parent  # Locate the scripts directory.
REPOSITORY_ROOT = SCRIPT_DIR.parent  # Locate the repository root.
CHECKPOINT_PATH = REPOSITORY_ROOT / "checkpoints" / "best_model.pth"  # Resolve the checkpoint from the repository structure.
WINDOW_TITLE = "Drone Threat Detection"  # Set the application title.
DRONE_CLASS_ID = 1  # Match the notebook's Background=0, DRONE=1 mapping.
DISPLAY_MAX_WIDTH = 1200  # Limit the preview width inside the window.
DISPLAY_MAX_HEIGHT = 800  # Limit the preview height inside the window.
IMAGE_FILE_TYPES = (("Image files", "*.jpg *.jpeg *.png *.bmp"), ("All files", "*.*"))  # Define supported image-picker formats.
LOGGER = logging.getLogger(WINDOW_TITLE)  # Create the application logger.

def load_model(checkpoint_path: Path, device: torch.device) -> tuple[torch.nn.Module, dict[str, Any]]:
    """Rebuild the notebook's Faster R-CNN architecture and load its saved weights."""
    if not checkpoint_path.is_file():  # Verify the expected repository checkpoint exists.
        raise FileNotFoundError(f"Model checkpoint not found: {checkpoint_path}")  # Explain the exact missing path.
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)  # Load the tensor-only checkpoint safely.
    required_keys = {"model_name", "model_state_dict", "num_classes", "class_names", "min_image_size", "max_image_size", "confidence_threshold", "nms_threshold"}  # Define the checkpoint fields required for inference.
    missing_keys = required_keys.difference(checkpoint)  # Identify absent checkpoint metadata.
    if missing_keys:  # Reject incomplete checkpoint files.
        raise ValueError(f"Checkpoint is missing required fields: {sorted(missing_keys)}")  # Report missing fields.
    if checkpoint["model_name"] != "FasterRCNN_ResNet50_FPN":  # Confirm the expected model architecture.
        raise ValueError(f"Unsupported model architecture: {checkpoint['model_name']}")  # Reject an incompatible checkpoint.
    if checkpoint["num_classes"] != 2 or checkpoint["class_names"] != ["Background", "DRONE"]:  # Verify the notebook's class mapping.
        raise ValueError("Checkpoint classes must be ['Background', 'DRONE'].")  # Reject incompatible class metadata.
    model = fasterrcnn_resnet50_fpn(weights=None, weights_backbone=None, min_size=int(checkpoint["min_image_size"]), max_size=int(checkpoint["max_image_size"]), box_score_thresh=0.0, box_nms_thresh=float(checkpoint["nms_threshold"]))  # Recreate the trained architecture without downloading COCO weights.
    classifier_features = model.roi_heads.box_predictor.cls_score.in_features  # Read the classifier input dimension.
    model.roi_heads.box_predictor = FastRCNNPredictor(classifier_features, int(checkpoint["num_classes"]))  # Recreate the notebook's two-class prediction head.
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)  # Restore the trained model parameters.
    model.to(device)  # Move the model to the selected inference device.
    model.eval()  # Switch the model to inference mode.
    return model, checkpoint  # Return the loaded model and its metadata.

def run_inference(model: torch.nn.Module, image: Image.Image, device: torch.device, threshold: float) -> list[tuple[list[float], float]]:
    """Run single-image inference and return DRONE boxes above the confidence threshold."""
    if not 0.0 <= threshold <= 1.0:  # Validate the user-provided confidence threshold.
        raise ValueError("Confidence threshold must be between 0.0 and 1.0.")  # Explain the valid range.
    image_tensor = to_tensor(image.convert("RGB")).to(device)  # Convert the RGB image to a float tensor.
    with torch.inference_mode():  # Disable gradient computation for inference.
        prediction = model([image_tensor])[0]  # Run Faster R-CNN on the selected image.
    boxes = prediction["boxes"].detach().cpu()  # Move predicted boxes to CPU memory.
    labels = prediction["labels"].detach().cpu()  # Move predicted class IDs to CPU memory.
    scores = prediction["scores"].detach().cpu()  # Move confidence scores to CPU memory.
    detections = [(box.tolist(), float(score)) for box, label, score in zip(boxes, labels, scores) if int(label) == DRONE_CLASS_ID and float(score) >= threshold]  # Keep DRONE predictions meeting the threshold.
    return detections  # Return the filtered detections.

def annotate_image(image: Image.Image, detections: list[tuple[list[float], float]]) -> Image.Image:
    """Draw green bounding boxes and confidence labels on a copy of the image."""
    result = image.convert("RGB").copy()  # Preserve the original image pixels.
    drawer = ImageDraw.Draw(result)  # Create the drawing context.
    font = ImageFont.load_default()  # Use a font available with Pillow.
    line_width = max(2, round(min(result.size) / 300))  # Scale box thickness to image dimensions.
    for box, score in detections:  # Draw every retained drone detection.
        x_min, y_min, x_max, y_max = box  # Unpack the predicted box coordinates.
        label = f"DRONE {score:.1%}"  # Format the class name and confidence.
        drawer.rectangle((x_min, y_min, x_max, y_max), outline="lime", width=line_width)  # Draw the bounding box.
        text_bounds = drawer.textbbox((x_min, y_min), label, font=font)  # Measure the label background.
        drawer.rectangle(text_bounds, fill="lime")  # Draw a high-contrast label background.
        drawer.text((x_min, y_min), label, fill="black", font=font)  # Draw the detection label.
    return result  # Return the annotated image.

class DroneDetectionGUI:
    """Provide image selection, confidence control, inference, and result display."""

    def __init__(self, root: tk.Tk, model: torch.nn.Module, device: torch.device, default_threshold: float) -> None:
        self.root = root  # Store the Tkinter root window.
        self.model = model  # Store the trained detector.
        self.device = device  # Store the selected inference device.
        self.source_image: Image.Image | None = None  # Store the selected source image.
        self.result_image: Image.Image | None = None  # Store the latest annotated result.
        self.preview_photo: ImageTk.PhotoImage | None = None  # Keep the Tkinter image reference alive.
        self.threshold_var = tk.StringVar(value=f"{default_threshold:.2f}")  # Initialize threshold from checkpoint metadata.
        self.status_var = tk.StringVar(value=f"Model loaded | Device: {device}")  # Initialize the status display.
        self.root.title(WINDOW_TITLE)  # Set the window title.
        self.root.geometry("1280x900")  # Set the initial window size.
        self.root.minsize(760, 560)  # Set a practical minimum window size.
        self._build_widgets()  # Create the GUI controls and image area.

    def _build_widgets(self) -> None:
        """Create the toolbar, image preview, and status bar."""
        toolbar = ttk.Frame(self.root, padding=10)  # Create the top control bar.
        toolbar.pack(fill=tk.X)  # Stretch the toolbar horizontally.
        ttk.Button(toolbar, text="Choose Image", command=self.choose_image).pack(side=tk.LEFT)  # Add the image picker.
        ttk.Label(toolbar, text="Confidence threshold").pack(side=tk.LEFT, padx=(18, 6))  # Label the confidence input.
        ttk.Entry(toolbar, textvariable=self.threshold_var, width=7).pack(side=tk.LEFT)  # Add the editable threshold.
        ttk.Button(toolbar, text="Run Detection", command=self.detect).pack(side=tk.LEFT, padx=10)  # Add the inference button.
        ttk.Button(toolbar, text="Save Result", command=self.save_result).pack(side=tk.LEFT)  # Add an option to save the annotated image.
        self.image_view = ttk.Label(self.root, text="Choose an image to run drone detection.", anchor=tk.CENTER)  # Create the image display area.
        self.image_view.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)  # Allow the preview to use available window space.
        ttk.Label(self.root, textvariable=self.status_var, anchor=tk.W, padding=8).pack(fill=tk.X, side=tk.BOTTOM)  # Add an inference status bar.

    def choose_image(self) -> None:
        """Open a Windows image picker and run inference on the selected image."""
        selected_file = filedialog.askopenfilename(title="Select an image", filetypes=IMAGE_FILE_TYPES)  # Open the native image picker.
        if not selected_file:  # Handle a cancelled file picker.
            return  # Keep the current image and result unchanged.
        try:  # Load the selected image safely.
            with Image.open(selected_file) as image_file:  # Open the source file with a context manager.
                self.source_image = image_file.convert("RGB")  # Store an independent RGB copy.
            self.detect()  # Run detection immediately after image selection.
        except (OSError, ValueError) as error:  # Catch unsupported or corrupted image files.
            messagebox.showerror("Image error", str(error))  # Show the image-loading error.

    def detect(self) -> None:
        """Run model inference and display the annotated image."""
        if self.source_image is None:  # Ensure an image has been selected.
            messagebox.showinfo("No image selected", "Choose an image before running detection.")  # Explain the required action.
            return  # Stop before inference.
        try:  # Parse the threshold and run inference.
            threshold = float(self.threshold_var.get())  # Convert the threshold entry into a number.
            detections = run_inference(self.model, self.source_image, self.device, threshold)  # Run the trained detector.
            self.result_image = annotate_image(self.source_image, detections)  # Draw the predicted bounding boxes.
            preview = self.result_image.copy()  # Create a display copy.
            preview.thumbnail((DISPLAY_MAX_WIDTH, DISPLAY_MAX_HEIGHT), Image.Resampling.LANCZOS)  # Resize only the preview to fit the window.
            self.preview_photo = ImageTk.PhotoImage(preview)  # Convert the preview into a Tkinter-compatible image.
            self.image_view.configure(image=self.preview_photo, text="")  # Display the annotated image.
            self.status_var.set(f"{len(detections)} drone detection(s) | Threshold: {threshold:.2f} | Device: {self.device}")  # Report the inference result.
        except (ValueError, RuntimeError) as error:  # Catch invalid thresholds and inference errors.
            messagebox.showerror("Detection error", str(error))  # Show the error to the user.
            LOGGER.exception("Inference failed")  # Preserve diagnostic details in the log.

    def save_result(self) -> None:
        """Save the latest annotated image to a user-selected file."""
        if self.result_image is None:  # Ensure an inference result exists.
            messagebox.showinfo("No result", "Run detection before saving a result.")  # Explain why saving is unavailable.
            return  # Stop without opening the save dialog.
        output_file = filedialog.asksaveasfilename(title="Save detection result", defaultextension=".jpg", filetypes=(("JPEG image", "*.jpg"), ("PNG image", "*.png")))  # Ask where to save the result.
        if not output_file:  # Handle a cancelled save dialog.
            return  # Keep the current result unchanged.
        try:  # Save the annotated image.
            self.result_image.save(output_file)  # Write the result using the selected extension.
            self.status_var.set(f"Saved result: {output_file}")  # Report the saved file path.
        except OSError as error:  # Catch file-system and image-encoding errors.
            messagebox.showerror("Save error", str(error))  # Explain why the result could not be saved.

def main() -> None:
    """Load the repository checkpoint and launch the Windows desktop GUI."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")  # Configure concise application logging.
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")  # Prefer CUDA when available.
    try:  # Load the trained detector and launch the GUI.
        model, checkpoint = load_model(CHECKPOINT_PATH, device)  # Load the repository's best checkpoint.
        LOGGER.info("Loaded epoch %s checkpoint from %s", checkpoint.get("epoch", "unknown"), CHECKPOINT_PATH)  # Report the checkpoint details.
        root = tk.Tk()  # Create the main GUI window.
        DroneDetectionGUI(root, model, device, float(checkpoint["confidence_threshold"]))  # Build the application with the saved default threshold.
        root.mainloop()  # Start the Tkinter event loop.
    except (FileNotFoundError, ValueError, RuntimeError, OSError, tk.TclError) as error:  # Handle model-loading and GUI startup errors.
        LOGGER.exception("Application startup failed")  # Record the full startup traceback.
        try:  # Show a native error dialog when possible.
            messagebox.showerror("Startup error", str(error))  # Display the startup problem.
        except tk.TclError:  # Handle environments where a GUI dialog cannot be created.
            LOGGER.error("Unable to display a GUI error dialog.")  # Report the unavailable GUI.
        raise SystemExit(1) from error  # Exit with a non-zero status.

if __name__ == "__main__":  # Run the application only when executed directly.
    main()  # Launch the inference GUI.
