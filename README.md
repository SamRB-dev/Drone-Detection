<p align="center">
  <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=700&size=28&pause=1000&color=00A6FB&center=true&vCenter=true&width=650&lines=Drone+Threat+Detection+with+CNN" alt="Drone Threat Detection with CNN" />
</p>

<p align="center">
  <strong>Vision-Based UAV Detection Using Faster R-CNN</strong>
</p>

<p align="center">
  Deep learning-based drone detection using computer vision, PyTorch, and Faster R-CNN with a ResNet-50 Feature Pyramid Network backbone.
</p>

---

## Overview

Drone-Detection is a computer vision project focused on detecting unmanned aerial vehicles (UAVs) in RGB images.

The system uses **Faster R-CNN with a ResNet-50-FPN backbone**, fine-tuned on the DUT Anti-UAV dataset to detect drones and localize them using bounding boxes.

The project covers the complete object detection workflow:

- Dataset inspection and annotation processing.
- Pascal VOC XML parsing and bounding-box validation.
- Reproducible training, validation, and testing splits.
- Transfer learning with COCO-pretrained Faster R-CNN.
- Model training and checkpoint management.
- Precision, recall, F1-score, and AP@0.50 evaluation.
- Confidence-threshold calibration.
- Image-based inference through a desktop GUI.

The trained model can be used through a graphical application that allows a user to select an image and view drone detections directly.

## Dataset

### DUT Anti-UAV

The project uses the **DUT Anti-UAV** dataset.

**Dataset repository:** [wangdongdut/DUT-Anti-UAV](https://github.com/wangdongdut/DUT-Anti-UAV)

| Property | Description |
|---|---|
| Dataset | DUT Anti-UAV |
| Input | RGB images |
| Annotation format | Pascal VOC XML |
| Detection target | UAV / Drone |
| Model foreground class | DRONE |

### Dataset Statistics

| Split | Images | Annotated drone objects |
|---|---:|---:|
| Training | 4,160 | — |
| Validation | 520 | — |
| Internal test | 520 | 528 |
| External test | 2,200 | 2,245 |
| Original training dataset | 5,200 | 5,243 |

The original training dataset contains three images without annotated drone objects. These negative samples are retained during dataset preparation.

### Annotation Processing

The data pipeline performs:

1. Image and XML annotation matching.
2. XML parsing of UAV bounding boxes.
3. Image-dimension verification.
4. Bounding-box coordinate validation.
5. Pascal VOC coordinate conversion.
6. Bounding-box clipping to image boundaries.
7. Invalid and degenerate box rejection.
8. Conversion into PyTorch detection targets.

The model uses the following class mapping:

| Class ID | Class |
|---:|---|
| 0 | Background |
| 1 | DRONE |

The dataset is divided into training, validation, and internal test splits using a reproducible random seed of `42`.

The internal split is image-level rather than sequence-level.

---

## Model Architecture

The detector is based on **Faster R-CNN with a ResNet-50 Feature Pyramid Network backbone**.

| Component | Configuration |
|---|---|
| Detector | Faster R-CNN |
| Backbone | ResNet-50 |
| Feature extractor | Feature Pyramid Network |
| Initial weights | COCO pretrained |
| Classification head | Custom two-class predictor |
| Classes | Background, DRONE |
| Minimum image size | 640 pixels |
| Maximum image size | 800 pixels |
| NMS IoU threshold | 0.50 |

### Detection Pipeline

1. An RGB image is loaded and converted into a tensor.
2. ResNet-50 extracts visual features.
3. FPN produces multi-scale feature maps.
4. The Region Proposal Network generates candidate regions.
5. RoI processing performs classification and bounding-box regression.
6. Non-Maximum Suppression removes overlapping detections.
7. The detector returns bounding boxes, class labels, and confidence scores.

The original COCO prediction head is replaced with a custom head for the two project classes.

---

## Training Configuration

The model is trained using supervised object detection and transfer learning.

| Parameter | Value |
|---|---:|
| Model | Faster R-CNN ResNet-50-FPN |
| Optimizer | SGD |
| Learning rate | 0.005 |
| Momentum | 0.90 |
| Weight decay | 0.0005 |
| Batch size | 4 |
| Configured epochs | 30 |
| Completed epochs | 30 |
| Scheduler | StepLR |
| Scheduler step size | 10 |
| Scheduler gamma | 0.10 |
| Random seed | 42 |
| DataLoader workers | 2 |
| Mixed precision | Enabled when supported |

### Training Results

| Metric | Result |
|---|---:|
| Best validation epoch | 3 |
| Best validation loss | 0.0960 |
| Final training loss | 0.0269 |
| Final validation loss | 0.1857 |
| Training duration | Approximately 171.7 minutes |

The best model checkpoint is selected using validation loss.

---

## Evaluation

The detector is evaluated on an internal held-out test split and a separate external test dataset.

### Evaluation Metrics

| Metric | Description |
|---|---|
| Precision | Fraction of predicted detections that are correct |
| Recall | Fraction of ground-truth drones detected |
| F1-score | Harmonic mean of precision and recall |
| AP@0.50 | Average Precision at IoU 0.50 |
| IoU | Intersection over Union |

A predicted bounding box is considered a true positive when its IoU with an unmatched ground-truth box is at least `0.50`.

### Internal Test Results

Results at a confidence threshold of `0.30`:

| Metric | Result |
|---|---:|
| Precision | 93.00% |
| Recall | 88.07% |
| F1-score | 90.47% |
| AP@0.50 | 89.60% |
| True positives | 465 |
| False positives | 35 |
| False negatives | 63 |

### External Test Results

The external test dataset contains 2,200 images and 2,245 annotated drone objects.

| Metric | Threshold 0.30 | Threshold 0.90 |
|---|---:|---:|
| Precision | 48.43% | 85.81% |
| Recall | 94.34% | 89.71% |
| F1-score | 64.01% | 87.72% |
| AP@0.50 | 92.15% | 92.15% |
| True positives | 2,118 | 2,014 |
| False positives | 2,255 | 333 |
| False negatives | 127 | 231 |

Increasing the confidence threshold reduces false-positive detections, improving precision at the cost of some recall.

### Confidence Threshold Calibration

The validation dataset is used to select a confidence threshold based on F1-score.

| Parameter | Result |
|---|---:|
| Selected threshold | 0.90 |
| IoU threshold | 0.50 |
| Validation precision | 88.47% |
| Validation recall | 84.76% |
| Validation F1-score | 86.58% |

The calibrated threshold is then evaluated on the external test dataset.

**Note:** AP@0.50 is independent of the selected operating confidence threshold in this evaluation because it is calculated from confidence-ranked predictions.

---

## Inference GUI

The project includes a desktop application for image-based drone detection.

The GUI:

- Loads the trained Faster R-CNN checkpoint.
- Allows the user to select an image through a file picker.
- Runs inference on the selected image.
- Displays predicted drone bounding boxes.
- Shows confidence scores.
- Supports an adjustable confidence threshold.
- Uses CUDA when available and falls back to CPU.

### GUI Structure

```text
Drone-Detection/
│
├── checkpoints/
│   ├── best_model.pth
│   └── last_model.pth
│
├── scripts/
│   └── drone_gui_windows.py
│
└── ...
```

The trained model is stored at:

`checkpoints/best_model.pth`

The GUI script should resolve this checkpoint relative to the repository root or its own location, depending on its implementation.

---

## Development Environment: Windows + WSL 2

The recommended development and inference environment is **Ubuntu running through WSL 2**.

The Windows host provides the desktop environment, while WSL provides a Linux development environment for Python, PyTorch, and the inference application.

### Why WSL 2?

The initial native Windows Python environment encountered an Application Control restriction when loading the `_lzma` extension.

Using WSL 2 avoids depending on that particular Windows Python installation and provides a separate Linux environment.

Additional benefits include:

- Linux-compatible Python dependencies.
- Isolated dependency management with `uv`.
- Better compatibility with common machine-learning workflows.
- Optional NVIDIA GPU acceleration through WSL 2.

### Install WSL 2

Open PowerShell as Administrator:

```powershell
wsl --install -d Ubuntu
```

Restart Windows if required, then launch Ubuntu and complete the initial user setup.

### Install Development Tools

Inside Ubuntu:

```bash
sudo apt update
sudo apt upgrade -y
sudo apt install -y git curl python3-tk
```

Install `uv`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc
```

Verify the installation:

```bash
uv --version
```

### Access the Windows Repository

The Windows repository:

```text
C:\Users\badho\Desktop\Drone-Detection
```

Can be accessed from WSL using:

```bash
cd /mnt/c/Users/badho/Desktop/Drone-Detection
```

This allows the same repository to be accessed from Windows and Linux.

For intensive training workloads, moving the repository into the WSL Linux filesystem may provide better filesystem performance.

### Create a Virtual Environment

From the repository root:

```bash
uv venv --python 3.11
source .venv/bin/activate
```

Install the inference dependencies:

```bash
uv pip install torch torchvision pillow
```

For GPU inference, install a CUDA-enabled PyTorch build compatible with the WSL environment and NVIDIA driver.

### Verify the Environment

```bash
python -c "import torch, torchvision, lzma; print('PyTorch:', torch.__version__); print('Torchvision:', torchvision.__version__); print('CUDA available:', torch.cuda.is_available())"
```

Check NVIDIA GPU access:

```bash
nvidia-smi
```

If CUDA is configured correctly, PyTorch should report:

```text
CUDA available: True
```

### Run the GUI

From the repository root:

```bash
python scripts/drone_gui_windows.py
```

WSL 2 supports Linux graphical applications through WSLg on supported Windows systems. Tkinter can therefore display the image-selection window without requiring a separate X server in a supported WSLg setup.

If the GUI cannot open, check that WSLg is available and that the `python3-tk` package is installed.

---

## Project Outputs

The experiment bundle contains:

```text
Drone-Detection/
│
├── checkpoints/
│   ├── best_model.pth
│   └── last_model.pth
│
└── results/
    ├── UAV_Drone_Detection_Research_Dossier.pdf
    ├── performance_evaluation_report.pdf
    ├── experiment_config.json
    ├── experiment_run_record.json
    ├── test_metrics.json
    ├── calibration_config.json
    ├── confidence_threshold_calibration.csv
    ├── split_manifest.json
    ├── training.log
    ├── training_history.csv
    │
    ├── figures/
    │   ├── annotation_review.pdf
    │   ├── coordinate_convention_review.pdf
    │   ├── loss_curves.png
    │   └── test_predictions.png
    │
    └── predictions/
        └── ...
```

### Important Files

| File | Purpose |
|---|---|
| `best_model.pth` | Best validation checkpoint |
| `last_model.pth` | Final training checkpoint |
| `experiment_config.json` | Model and training configuration |
| `experiment_run_record.json` | Recorded experiment metadata and metrics |
| `test_metrics.json` | Internal test metrics |
| `calibration_config.json` | Selected confidence threshold |
| `confidence_threshold_calibration.csv` | Threshold calibration results |
| `training_history.csv` | Training and validation loss history |
| `training.log` | Training execution log |
| `split_manifest.json` | Reproducible dataset split information |

---

## Limitations

- **Image-level splitting:** The internal dataset split is not sequence-aware. Related video frames may appear across different splits.
- **Domain shift:** External evaluation shows that the model's precision is sensitive to the confidence threshold and dataset distribution.
- **Negative-image coverage:** The external test dataset contains annotated drone objects in all images. Drone-free false-alarm performance has not been established.
- **No temporal tracking:** The current system performs image-based detection and does not implement tracking across video frames.
- **Custom AP implementation:** AP@0.50 is a custom single-class 101-point interpolated metric, not COCO mAP.
- **Deployment scope:** The current GUI supports image inference, not real-time video processing or autonomous interception.

---

## Future Improvements

Potential engineering extensions include:

- Real-time video-based drone detection.
- Multi-object tracking.
- Drone-versus-bird classification.
- Hard-negative mining.
- Evaluation on dedicated drone-free scenes.
- Small-object detection improvements.
- ONNX export and inference optimization.
- Edge deployment on embedded GPU platforms.
- Integration with UAV surveillance and autonomous monitoring systems.

---

## References

1. [DUT Anti-UAV Dataset](https://github.com/wangdongdut/DUT-Anti-UAV)
2. Ren et al., *Faster R-CNN: Towards Real-Time Object Detection with Region Proposal Networks*.
3. [PyTorch Documentation](https://pytorch.org/docs/stable/index.html)
4. [Torchvision Documentation](https://pytorch.org/vision/stable/index.html)
5. [WSL Installation Guide](https://learn.microsoft.com/en-us/windows/wsl/install)
6. [NVIDIA CUDA on WSL Guide](https://docs.nvidia.com/cuda/wsl-user-guide/index.html)
7. [uv Documentation](https://docs.astral.sh/uv/)

---

<p align="center">
  <strong>Drone Threat Detection with Deep Learning</strong>
  <br>
  Faster R-CNN · ResNet-50-FPN · PyTorch · Computer Vision · WSL 2
</p>