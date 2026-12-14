# Scripts — Setup and Usage

This directory contains the interactive terminal interface for running the trained Faster R-CNN drone detector.

## 1. Prerequisites

- Linux or WSL2
- Git and Git LFS
- [uv](https://docs.astral.sh/uv/)
- Python 3.11

Python 3.11 is the recommended project runtime. The commands below assume you run them from the repository root, not from inside `scripts/`.

## 2. Clone the repository

If you have not cloned the project yet:

```bash
git clone https://github.com/SamRB-dev/Drone-Detection.git
cd Drone-Detection
```

If you already have the repository, update it:

```bash
git pull --ff-only origin main
```

## 3. Install uv

If uv is not installed, use the official installer:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Restart your terminal or reload your shell configuration, then verify:

```bash
uv --version
```

## 4. Initialize the uv project

From the repository root:

```bash
uv python install 3.11
uv init --bare
uv python pin 3.11
```

- `uv python install 3.11` installs the Python runtime managed by uv.
- `uv init --bare` creates the project metadata (`pyproject.toml`) without generating starter source files.
- `uv python pin 3.11` records the project Python version in `.python-version`.

If the repository already contains a `pyproject.toml`, do not run `uv init` again; continue with the dependency installation step.

## 5. Add the required packages

Run this from the repository root:

```bash
uv add torch torchvision textual rich-pixels pillow
```

These packages provide:

| Package | Purpose |
| --- | --- |
| `torch` | Model execution and tensor operations |
| `torchvision` | Faster R-CNN architecture and image detection utilities |
| `textual` | Interactive terminal user interface |
| `rich-pixels` | Image previews rendered in the terminal |
| `pillow` | Image loading, conversion, and saving |

`uv add` records dependencies in `pyproject.toml`, updates `uv.lock`, and synchronizes the project environment.

### PyTorch and CUDA

The command above installs the PyTorch packages resolved from the configured package index. For NVIDIA GPU inference, make sure the installed PyTorch build is compatible with the CUDA driver/runtime available in your WSL2 environment. If it is not, follow the official PyTorch installation selector and use the matching PyTorch package index when adding or reinstalling `torch` and `torchvision`.

Check whether PyTorch can see your GPU:

```bash
uv run python -c "import torch; print('PyTorch:', torch.__version__); print('CUDA available:', torch.cuda.is_available())"
```

The application automatically uses CUDA when available and otherwise falls back to CPU.

## 6. Download the model checkpoint

The trained checkpoint is stored with Git LFS. After cloning or pulling the repository, retrieve the actual checkpoint files:

```bash
git lfs install
git lfs pull
git lfs checkout
```

Verify that `model/best_model.pth` is a real checkpoint and not a small Git LFS pointer:

```bash
ls -lh model/best_model.pth
head -c 80 model/best_model.pth
```

If the first line says `version https://git-lfs.github.com/spec/v1`, the LFS object has not been downloaded correctly. Run `git lfs pull` again and check your Git LFS access.

## 7. Run the TUI with uv

Run from the repository root:

```bash
uv run python scripts/drone_detection_tui.py
```

Using `uv run` automatically creates or synchronizes the project's virtual environment from `pyproject.toml` and `uv.lock`, then runs the application.

You do not need to activate `.venv` manually.

## 8. Use images from your Windows Downloads folder

You do not need to manually copy images into the Linux filesystem. WSL mounts your Windows drives under `/mnt/`.

For example, if your Windows account folder is `badho`, the Downloads folder is:

```bash
# This is what's happening: Open the Windows Downloads folder from WSL.
ls "/mnt/c/Users/badho/Downloads"
```

In the TUI:

1. Start the application from the repository root.
2. In the **IMAGE BROWSER** path field, enter `/mnt/c/Users/badho/Downloads`.
3. Select **Open**.
4. Choose an image from the directory tree.

Replace `badho` with your actual Windows user-folder name. If Windows is installed on another drive, use its mount point, such as `/mnt/d/Users/<WindowsUser>/Downloads`.

Alternatively, copy an image into the project:

```bash
# This is what's happening: Copy one image from Windows Downloads into a project test folder.
mkdir -p datasets/inference_samples
cp "/mnt/c/Users/badho/Downloads/drone.jpg" datasets/inference_samples/
```

Then browse to `datasets/inference_samples` in the TUI. The app can browse any directory accessible to your WSL user; the image does not need to be inside the repository.

## 9. Basic usage

1. Wait for the model status to show **LOADED**.
2. Enter an image directory in the browser path field and select **Open**.
3. Select an image from the directory tree.
4. Set the confidence threshold (between `0.30` and `1.00`).
5. Select **Run detection** or press `r`.
6. Review the annotated preview, detection count, confidence scores, and inference time.
7. Select **Save output** to write the annotated PNG to `outputs/inference/`.
8. Press `q` to exit.

The interface accepts JPG, JPEG, PNG, BMP, TIFF, and WEBP images.

## 10. Troubleshooting

- **Checkpoint loading error:** Run `git lfs pull` and verify that `model/best_model.pth` is not an LFS pointer.
- **CUDA unavailable:** The app will use CPU. Check your WSL2 NVIDIA driver setup and the installed PyTorch build if GPU inference is expected.
- **Missing package:** Run `uv sync` from the repository root to synchronize dependencies recorded in the project files.
- **Wrong working directory:** Launch the script from the repository root so the relative checkpoint and output paths resolve correctly.
