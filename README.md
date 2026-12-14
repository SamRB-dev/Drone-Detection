# Drone-Detection

<p align="center">
  <img src="https://readme-typing-svg.demolab.com?font=Fira+Code&weight=700&size=28&pause=1000&color=00A6FB&center=true&vCenter=true&width=650&lines=Drone+Threat+Detection+with+CNN" alt="Drone Threat Detection with CNN" />
</p>

<p align="center">
  <strong>Vision-Based UAV Detection Using Faster R-CNN</strong>
</p>

<p align="center">
  Deep learning-based detection of unmanned aerial vehicles in RGB images using a custom-trained Faster R-CNN detector.
</p>

---

## Overview

This project implements a vision-based drone detection system using **Faster R-CNN with a ResNet-50 Feature Pyramid Network (FPN)** backbone.

The detector identifies visible UAVs in RGB images and returns:

- Bounding-box coordinates for detected drones.
- Object classification (`DRONE`).
- Confidence scores for each detection.

The model is initialized with COCO-pretrained detection weights and fine-tuned for a single foreground class: `DRONE`.

The implementation uses PyTorch and Torchvision, with a complete pipeline covering dataset inspection, annotation processing, model training, validation, evaluation, confidence calibration, and inference.

## Dataset

### DUT Anti-UAV

The primary training dataset is **DUT Anti-UAV**.

- **Dataset repository:** [wangdongdut/DUT-Anti-UAV](https://github.com/wangdongdut/DUT-Anti-UAV)
- **Dataset:** DUT Anti-UAV
- **Annotation format:** Pascal VOC XML
- **Input modality:** RGB images
- **Detection target:** UAV / Drone

The project uses the UAV annotations provided in the dataset. The original XML class name `UAV` is mapped to the model's internal class name `DRONE`.

### Dataset Statistics

| Dataset | Images | Annotated Drone Objects |
|---|---:|---:|
| Training split | 4,159 | — |
| Validation split | 520 | 525 |
| Internal test split | 520 | 528 |
| External test dataset | 2,200 | 2,245 |
| Original training dataset | 5,200 | 5,243 |

The original training dataset contains three images without annotated drone objects. These negative samples are distributed across the training, validation, and internal test splits.

The external test dataset is evaluated separately from the training dataset.

### Dataset Structure

The notebook expects the training dataset to follow this structure:

```text
dut-anti-uav-train/
└── train/
    ├── img/
    │   ├── image_001.jpg
    │   ├── image_002.jpg
    │   └── ...
    └── xml/
        ├── image_001.xml
        ├── image_002.xml
        └── ...
```

The external test dataset follows:

```text
dut-anti-uav-test/
└── test/
    ├── img/
    │   ├── image_001.jpg
    │   └── ...
    └── xml/
        ├── image_001.xml
        └── ...
```

### Annotation Processing

The dataset pipeline includes:

1. Matching image files with their corresponding XML annotations.
2. Checking image and annotation dimensions.
3. Verifying that the expected `UAV` class is present.
4. Validating bounding-box coordinates.
5. Converting Pascal VOC coordinates to zero-based coordinates.
6. Clipping bounding boxes to image boundaries.
7. Rejecting invalid or degenerate bounding boxes.
8. Converting annotations into PyTorch detection targets.

The internal class mapping is:

| Class ID | Class |
|---:|---|
| 0 | Background |
| 1 | DRONE |

The dataset is split reproducibly using random seed `42`, with an 80/10/10 training, validation, and internal test allocation.

---

## Model Architecture

The project uses **Faster R-CNN with a ResNet-50-FPN backbone**, implemented through Torchvision's detection API.

### Architecture Configuration

| Component | Configuration |
|---|---|
| Object detector | Faster R-CNN |
| Backbone | ResNet-50 |
| Feature extractor | Feature Pyramid Network |
| Pretrained weights | COCO detection weights |
| Classification head | Custom two-class predictor |
| Foreground class | DRONE |
| Background class | Background |
| Input format | RGB |
| Minimum image size | 640 pixels |
| Maximum image size | 800 pixels |
| Non-Maximum Suppression IoU | 0.50 |

### Detection Pipeline

The inference process follows this sequence:

1. Load an RGB image.
2. Convert the image into a PyTorch tensor.
3. Pass the image through the ResNet-50 backbone.
4. Extract multi-scale feature maps using FPN.
5. Generate region proposals through the Region Proposal Network (RPN).
6. Perform region-based classification and bounding-box regression.
7. Apply Non-Maximum Suppression.
8. Return predicted bounding boxes, labels, and confidence scores.

The original COCO classification head is replaced with a custom predictor containing two classes: background and drone.

---

## Training Configuration

The detector is trained using supervised object detection with bounding-box annotations.

### Hyperparameters

| Parameter | Value |
|---|---:|
| Optimizer | Stochastic Gradient Descent (SGD) |
| Initial learning rate | 0.005 |
| Momentum | 0.90 |
| Weight decay | 0.0005 |
| Batch size | 4 |
| Configured epochs | 30 |
| LR scheduler | StepLR |
| Scheduler step size | 10 |
| Scheduler gamma | 0.10 |
| Random seed | 42 |
| DataLoader workers | 2 |
| Mixed precision | Enabled when CUDA is available |

### Optimization Strategy

The training pipeline includes:

- SGD optimization.
- Step-based learning-rate decay.
- Automatic mixed precision on CUDA.
- Gradient scaling.
- Training and validation loss tracking.
- Non-finite loss detection.
- Best-model checkpoint selection.
- Latest-model checkpoint saving.

The best checkpoint is selected using validation loss.

The recorded experiment identifies **epoch 4** as the best validation checkpoint.

---

## Evaluation Methodology

The model is evaluated on both an internal held-out test split and a separate external test dataset.

### Evaluation Metrics

The implementation calculates:

| Metric | Description |
|---|---|
| Precision | Proportion of predicted detections that are correct |
| Recall | Proportion of ground-truth drones successfully detected |
| F1-score | Harmonic mean of precision and recall |
| AP@0.50 | Average Precision at an IoU threshold of 0.50 |
| IoU | Intersection over Union between predicted and ground-truth boxes |

A prediction is considered a true positive when its IoU with an unmatched ground-truth bounding box is at least `0.50`.

The evaluation implementation uses confidence-ranked, one-to-one matching between predictions and ground-truth objects.

### Internal Test Results

The internal test split contains 520 images and 528 annotated drone objects.

Results at a confidence threshold of `0.30`:

| Metric | Result |
|---|---:|
| Precision | 91.39% |
| Recall | 88.45% |
| F1-score | 89.89% |
| AP@0.50 | 90.37% |
| True Positives | 467 |
| False Positives | 44 |
| False Negatives | 61 |

### External Test Results

The external test dataset contains 2,200 images and 2,245 annotated drone objects.

The model is evaluated at two confidence thresholds.

| Metric | Threshold 0.30 | Threshold 0.80 |
|---|---:|---:|
| Precision | 70.88% | 92.16% |
| Recall | 93.23% | 89.00% |
| F1-score | 80.53% | 90.55% |
| AP@0.50 | 92.85% | 92.85% |
| True Positives | 2,093 | 1,998 |
| False Positives | 860 | 170 |
| False Negatives | 152 | 247 |

The higher confidence threshold reduces false-positive detections and improves precision, while reducing recall.

---

## Confidence Threshold Calibration

Instead of relying exclusively on a manually selected confidence threshold, the project evaluates multiple thresholds using the validation dataset.

The tested thresholds range from `0.10` to `0.90`, in increments of `0.10`.

The selected threshold is the one that produces the highest validation F1-score.

### Calibration Results

| Parameter | Value |
|---|---:|
| Selected confidence threshold | 0.80 |
| IoU threshold | 0.50 |
| Validation precision | 95.32% |
| Validation recall | 85.33% |
| Validation F1-score | 90.05% |
| True Positives | 448 |
| False Positives | 22 |
| False Negatives | 77 |

The calibrated threshold is then applied to the external test dataset without modifying the model weights.

**Important:** Confidence calibration changes the detection operating point, not the trained model.

---

## Detection Visualization

The notebook includes qualitative inference and bounding-box visualization.

Predictions are displayed using confidence-based colors:

| Bounding-box color | Confidence |
|---|---|
| 🟩 Green | 80–100% |
| 🟨 Yellow | 50–79% |
| 🟥 Red | 30–49% |
| Hidden | Below 30% |

This makes it easier to inspect detection confidence and identify potential false positives or missed detections.

---

## Implementation Workflow

The project is organized into the following stages:

```text
                 DUT Anti-UAV Dataset
                          |
                          v
               Dataset Integrity Audit
                          |
                          v
                Pascal VOC XML Parser
                          |
                          v
             Image / Annotation Matching
                          |
                          v
              Train / Validation / Test
                          |
                          v
                  PyTorch DataLoaders
                          |
                          v
              Faster R-CNN Initialization
                          |
                          v
                 Model Fine-Tuning
                          |
                          v
               Training and Validation
                          |
                          v
                Best Model Checkpoint
                          |
              +-----------+-----------+
              |                       |
              v                       v
        Internal Testing       External Testing
              |                       |
              +-----------+-----------+
                          |
                          v
              Confidence Calibration
                          |
                          v
                Final Model Evaluation
                          |
                          v
                 Inference and Output
```

### Notebook Implementation

The main implementation is available in:

`drone-threat-detection-final.ipynb`

The notebook contains:

1. Environment and configuration initialization.
2. Dataset discovery and integrity checks.
3. Pascal VOC annotation parsing.
4. Reproducible dataset splitting.
5. PyTorch Dataset and DataLoader implementation.
6. Faster R-CNN model initialization.
7. Optimizer and learning-rate scheduler configuration.
8. Training and validation functions.
9. Checkpoint management.
10. Internal test evaluation.
11. Detection visualization.
12. External dataset evaluation.
13. Confidence threshold calibration.
14. Deployment checkpoint preparation.

---

## Installation

### Requirements

The implementation uses:

- Python
- PyTorch
- Torchvision
- NumPy
- Pandas
- Matplotlib
- Pillow
- tqdm

Install the required packages:

```bash
pip install torch torchvision numpy pandas matplotlib pillow tqdm
```

Use compatible PyTorch and Torchvision versions. For GPU training, install a PyTorch build compatible with the installed CUDA environment.

### Execution Environment

The notebook is configured for Kaggle.

Expected training dataset path:

```text
/kaggle/input/datasets/sadimrahmanbadhan/dut-anti-uav-train/
```

Expected external test dataset path:

```text
/kaggle/input/datasets/sadimrahmanbadhan/dut-anti-uav-test/
```

Enable a GPU accelerator for practical training performance.

The notebook can select CPU execution when CUDA is unavailable, but training will be substantially slower.

---

## Model Inference

The deployment workflow uses the best validation checkpoint and the exported inference script.

Download the following files from the experiment output:

- `best_model.pth`
- `uav_detector.py`

Install compatible PyTorch, Torchvision, and Pillow versions on the deployment machine.

### Run Detection

```bash
python uav_detector.py \
    --checkpoint best_model.pth \
    --image input.jpg \
    --output detection.jpg
```

### Override Confidence Threshold

```bash
python uav_detector.py \
    --checkpoint best_model.pth \
    --image input.jpg \
    --output detection.jpg \
    --threshold 0.45
```

The output image contains the predicted drone bounding boxes and associated confidence scores.

---

## Project Outputs

The notebook organizes generated experiment outputs under `/kaggle/working/`.

```text
/kaggle/working/
│
├── checkpoints/
│   ├── best_model.pth
│   └── last_model.pth
│
└── results/
    ├── figures/
    ├── predictions/
    ├── experiment_config.json
    ├── test_metrics.json
    ├── confidence_threshold_calibration.csv
    ├── calibration_config.json
    └── ...
```

The main outputs are:

| Output | Purpose |
|---|---|
| `best_model.pth` | Model weights from the best validation checkpoint |
| `last_model.pth` | Latest training checkpoint |
| `experiment_config.json` | Experiment configuration |
| `test_metrics.json` | Internal test evaluation metrics |
| `confidence_threshold_calibration.csv` | Validation threshold comparison |
| `calibration_config.json` | Selected confidence threshold and calibration metadata |
| `figures/` | Training and evaluation plots |
| `predictions/` | Detection visualization outputs |

---

## Limitations and Considerations

- **Image-level splitting:** The internal dataset split is random at image level, not sequence-aware. Related video frames may appear across different splits, potentially inflating evaluation metrics.
- **Dataset domain shift:** The difference between internal and external precision indicates that performance depends on the evaluation data distribution.
- **Confidence threshold trade-off:** Increasing the confidence threshold reduces false positives but can also reduce recall.
- **Annotation coordinate convention:** The parser assumes the conventional Pascal VOC one-based left/top coordinate convention. The dataset's coordinate convention should be verified when pixel-level alignment is critical.
- **Evaluation implementation:** The custom AP@0.50 implementation is a single-class diagnostic metric. Established COCO or Pascal VOC evaluation tools should be used for publication-grade benchmarking.
- **No temporal tracking:** The current implementation performs image-based detection. It does not include multi-object tracking, temporal association, or video-level tracking logic.
- **Negative-image coverage:** The external evaluation dataset's recorded summary does not establish a representative drone-free evaluation set. False-alarm performance on a dedicated negative dataset therefore remains an open evaluation requirement.
- **Runtime requirements:** GPU memory, training duration, and package compatibility depend on the execution environment.

---

## Future Improvements

Potential engineering extensions include:

- Real-time video-based drone detection.
- Multi-object tracking across consecutive frames.
- Drone-versus-bird classification.
- Hard-negative mining to reduce false detections.
- Evaluation on dedicated drone-free scenes.
- Small-object detection improvements.
- Model optimization for edge deployment.
- ONNX export and inference acceleration.
- Integration with UAV surveillance or autonomous monitoring systems.

---

## References

1. **DUT Anti-UAV Dataset** — [GitHub Repository](https://github.com/wangdongdut/DUT-Anti-UAV)
2. **Faster R-CNN: Towards Real-Time Object Detection with Region Proposal Networks** — Ren et al.
3. **PyTorch** — [Official Documentation](https://pytorch.org/docs/stable/index.html)
4. **Torchvision Object Detection** — [Official Documentation](https://pytorch.org/vision/stable/models.html)

---

## Author

Developed as a deep learning engineering project focused on vision-based UAV detection and evaluation.

---

<p align="center">
  <strong>Drone Threat Detection with Deep Learning</strong>
  <br>
  Faster R-CNN · ResNet-50-FPN · PyTorch · Computer Vision
</p>