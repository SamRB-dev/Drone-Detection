# This is what's happening: Load the trained Faster R-CNN checkpoint, let the user choose an image, and display drone detections in a desktop GUI.
from __future__ import annotations  # Enable modern type-hint evaluation.
import logging  # Record application status and errors.
import tkinter as tk  # Build the desktop interface.
from pathlib import Path  # Handle checkpoint and image paths.
from tkinter import filedialog, messagebox, ttk  # Provide native file selection and GUI widgets.
from typing import Any  # Describe model output structures.
import torch  # Load the checkpoint and run inference.
from PIL import Image, ImageDraw, ImageFont, ImageTk  # Load, annotate, and display images.
from torchvision.models.detection import fasterrcnn_resnet50_fpn  # Recreate the trained detector.
from torchvision.models.detection.faster_rcnn import FastRCNNPredictor  # Recreate the two-class prediction head.
from torchvision.transforms.functional import to_tensor  # Convert RGB images to model input tensors.

# This is what's happening: Define application defaults and supported image formats.
APP_TITLE = "Drone Threat Detection"  # Set the window title.
DEFAULT_CHECKPOINT = Path("model") / "best_model.pth"  # Match the checkpoint path in the repository archive.
SUPPORTED_IMAGE_TYPES = (("Image files", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff"), ("All files", "*.*"))  # Define file-picker filters.
DISPLAY_MAX_WIDTH = 1100  # Limit the displayed image width.
DISPLAY_MAX_HEIGHT = 720  # Limit the displayed image height.
DRONE_CLASS_ID = 1  # Match the checkpoint's foreground class ID.
LOGGER = logging.getLogger(APP_TITLE)  # Create the application logger.

def load_detector(checkpoint_path: Path, device: torch.device) -> tuple[torch.nn.Module, dict[str, Any]]:
    """Rebuild the notebook's Faster R-CNN architecture and load its checkpoint."""
    if not checkpoint_path.is_file():  # Validate the checkpoint path.
        raise FileNotFoundError(f"Checkpoint not found: {checkpoint_path.resolve()}")  # Explain the missing file.
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)  # Load tensor weights and metadata safely.
    required_keys = {"model_name", "model_state_dict", "num_classes", "class_names", "min_image_size", "max_image_size", "confidence_threshold", "nms_threshold"}  # Define required checkpoint fields.
    missing_keys = required_keys.difference(checkpoint)  # Find missing metadata.
    if missing_keys:  # Reject incomplete checkpoints.
        raise ValueError(f"Checkpoint is missing required fields: {sorted(missing_keys)}")  # Report the exact problem.
    if checkpoint["model_name"] != "FasterRCNN_ResNet50_FPN":  # Verify the architecture identity.
        raise ValueError(f"Unsupported model architecture: {checkpoint['model_name']}")  # Reject incompatible checkpoints.
    if checkpoint["num_classes"] != 2 or checkpoint["class_names"] != ["Background", "DRONE"]:  # Verify the trained class mapping.
        raise ValueError("Expected exactly two classes: Background and DRONE.")  # Reject incompatible class metadata.
    model = fasterrcnn_resnet50_fpn(weights=None, weights_backbone=None, min_size=int(checkpoint["min_image_size"]), max_size=int(checkpoint["max_image_size"]), box_score_thresh=0.0, box_nms_thresh=float(checkpoint["nms_threshold"]))  # Build the same detector without downloading pretrained weights.
    in_features = model.roi_heads.box_predictor.cls_score.in_features  # Read the classifier input dimension.
    model.roi_heads.box_predictor = FastRCNNPredictor(in_features, int(checkpoint["num_classes"]))  # Replace the COCO head with the trained two-class head.
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)  # Restore all trained parameters.
    model.to(device)  # Move the detector to CPU or CUDA.
    model.eval()  # Disable training behavior for inference.
    return model, checkpoint  # Return the ready detector and its metadata.

def predict_image(model: torch.nn.Module, image: Image.Image, device: torch.device, threshold: float) -> list[tuple[list[float], float]]:
    """Run inference and return drone boxes with confidence scores."""
    if not 0.0 <= threshold <= 1.0:  # Validate the confidence threshold.
        raise ValueError("Confidence threshold must be between 0.0 and 1.0.")  # Report invalid input.
    image_tensor = to_tensor(image.convert("RGB")).to(device)  # Convert RGB pixels to a float tensor in the [0, 1] range.
    with torch.inference_mode():  # Disable gradient tracking for inference.
        prediction = model([image_tensor])[0]  # Run the detector on one image.
    boxes = prediction["boxes"].detach().cpu()  # Move predicted boxes to CPU memory.
    labels = prediction["labels"].detach().cpu()  # Move predicted class IDs to CPU memory.
    scores = prediction["scores"].detach().cpu()  # Move confidence scores to CPU memory.
    detections = [(box.tolist(), float(score)) for box, label, score in zip(boxes, labels, scores) if int(label) == DRONE_CLASS_ID and float(score) >= threshold]  # Keep confident drone detections only.
    return detections  # Return boxes and scores for visualization.

def draw_detections(image: Image.Image, detections: list[tuple[list[float], float]]) -> Image.Image:
    """Draw labeled bounding boxes on a copy of the input image."""
    output = image.convert("RGB").copy()  # Preserve the original image.
    drawer = ImageDraw.Draw(output)  # Create the annotation drawing context.
    font = ImageFont.load_default()  # Load a portable default font.
    for box, score in detections:  # Annotate every accepted drone detection.
        x1, y1, x2, y2 = box  # Unpack the predicted box coordinates.
        drawer.rectangle((x1, y1, x2, y2), outline="lime", width=max(2, round(min(output.size) / 300)))  # Draw the bounding box.
        label = f"DRONE {score:.1%}"  # Format the class and confidence.
        text_box = drawer.textbbox((x1, y1), label, font=font)  # Measure the label background.
        drawer.rectangle(text_box, fill="lime")  # Draw a high-contrast label background.
        drawer.text((x1, y1), label, fill="black", font=font)  # Draw the detection label.
    return output  # Return the annotated image.

class DroneDetectionApp:
    """Provide image selection, inference, and annotated-image display."""

    def __init__(self, root: tk.Tk, model: torch.nn.Module, device: torch.device, default_threshold: float) -> None:
        self.root = root  # Store the main window.
        self.model = model  # Store the loaded detector.
        self.device = device  # Store the inference device.
        self.current_image: Image.Image | None = None  # Track the selected source image.
        self.display_photo: ImageTk.PhotoImage | None = None  # Keep the displayed image alive.
        self.threshold_var = tk.StringVar(value=f"{default_threshold:.2f}")  # Initialize the threshold from checkpoint metadata.
        self.status_var = tk.StringVar(value=f"Ready | Device: {device}")  # Initialize the status text.
        self.root.title(APP_TITLE)  # Set the application title.
        self.root.geometry("1200x850")  # Set the initial window dimensions.
        self.root.minsize(700, 500)  # Prevent an unusably small window.
        self._build_layout()  # Create the GUI widgets.

    def _build_layout(self) -> None:
        """Create the toolbar, image area, and status line."""
        toolbar = ttk.Frame(self.root, padding=10)  # Create the top control bar.
        toolbar.pack(fill=tk.X)  # Stretch the toolbar horizontally.
        ttk.Button(toolbar, text="Choose Image", command=self.choose_image).pack(side=tk.LEFT)  # Add the image picker.
        ttk.Label(toolbar, text="Confidence threshold:").pack(side=tk.LEFT, padx=(18, 5))  # Add the threshold label.
        ttk.Entry(toolbar, textvariable=self.threshold_var, width=7).pack(side=tk.LEFT)  # Add an editable threshold field.
        ttk.Button(toolbar, text="Run Detection", command=self.run_detection).pack(side=tk.LEFT, padx=10)  # Add the inference button.
        self.image_label = ttk.Label(self.root, text="Choose an image to begin detection.", anchor=tk.CENTER)  # Create the image display area.
        self.image_label.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)  # Allow the image area to expand.
        ttk.Label(self.root, textvariable=self.status_var, anchor=tk.W, padding=8).pack(fill=tk.X, side=tk.BOTTOM)  # Add the status line.

    def choose_image(self) -> None:
        """Open an image picker and run detection on the selected image."""
        selected_path = filedialog.askopenfilename(title="Select an image", filetypes=SUPPORTED_IMAGE_TYPES)  # Ask the user for an image.
        if not selected_path:  # Handle cancellation.
            return  # Keep the current display unchanged.
        try:  # Handle image loading errors.
            self.current_image = Image.open(selected_path).convert("RGB")  # Load the selected image as RGB.
            self.run_detection()  # Run detection immediately after selection.
        except (OSError, ValueError) as error:  # Catch invalid or unreadable image files.
            messagebox.showerror("Image error", str(error))  # Explain the image-loading failure.

    def run_detection(self) -> None:
        """Run the detector and render the annotated result in the window."""
        if self.current_image is None:  # Ensure an image has been selected.
            messagebox.showinfo("Select an image", "Choose an image before running detection.")  # Guide the user.
            return  # Stop without running inference.
        try:  # Validate the threshold and run inference.
            threshold = float(self.threshold_var.get())  # Parse the confidence threshold.
            detections = predict_image(self.model, self.current_image, self.device, threshold)  # Generate drone detections.
            annotated = draw_detections(self.current_image, detections)  # Draw the predicted boxes.
            preview = annotated.copy()  # Create a display copy.
            preview.thumbnail((DISPLAY_MAX_WIDTH, DISPLAY_MAX_HEIGHT), Image.Resampling.LANCZOS)  # Fit the preview inside the GUI.
            self.display_photo = ImageTk.PhotoImage(preview)  # Convert the preview for Tkinter.
            self.image_label.configure(image=self.display_photo, text="")  # Display the annotated image.
            self.status_var.set(f"{len(detections)} drone detection(s) | Threshold: {threshold:.2f} | Device: {self.device}")  # Report inference results.
        except (ValueError, RuntimeError) as error:  # Catch invalid thresholds and inference failures.
            messagebox.showerror("Detection error", str(error))  # Show a useful error message.
            LOGGER.exception("Detection failed")  # Record diagnostic details.

def main() -> None:
    """Load the checkpoint and launch the desktop application."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")  # Configure application logging.
    script_dir = Path(__file__).resolve().parent  # Locate the directory containing this script.
    checkpoint_path = script_dir / DEFAULT_CHECKPOINT  # Resolve checkpoints/best_model.pth from the script directory.
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")  # Prefer CUDA when available.
    try:  # Load the model and start the GUI.
        model, checkpoint = load_detector(checkpoint_path, device)  # Restore the trained detector.
        threshold = float(checkpoint["confidence_threshold"])  # Use the checkpoint's saved default threshold.
        root = tk.Tk()  # Create the Tkinter root window.
        DroneDetectionApp(root, model, device, threshold)  # Initialize the detection interface.
        root.mainloop()  # Start the GUI event loop.
    except (FileNotFoundError, ValueError, RuntimeError, tk.TclError) as error:  # Handle startup and model-loading failures.
        LOGGER.exception("Application could not start")  # Record the full startup error.
        try:  # Show a GUI error when Tkinter is available.
            messagebox.showerror("Startup error", str(error))  # Display the startup failure.
        except tk.TclError:  # Handle systems without a graphical display.
            LOGGER.error("GUI error dialog is unavailable")  # Report the missing display environment.
        raise SystemExit(1) from error  # Exit with a failure status.

if __name__ == "__main__":  # Run only when this file is executed directly.
    main()  # Launch the application.
