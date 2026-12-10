# Indian plate recognition experiment

## ONNX plate detector

The current whole-photo command is `detect.py`. This experiment compared two plate-specific YOLOv9 exports and a transformer detector on 14 local vehicle validation photos and 141 IURS validation photos. Model choice and confidence threshold used the mean of the two validation F1 scores, giving each source equal weight. The checkpoints retain their published weights. [YOLOv9 plate models](https://github.com/ankandrew/open-image-models/releases/tag/assets) · [RT-DETRv2 plate model](https://huggingface.co/Topurrra/rtdetr-license-plate-detection-onnx)

The full IURS v1 download contains 19,309 COCO-labeled images, including augmented variants. The ZIP passed CRC verification and has SHA-256 `ae6f99cf67cfbc4a0701dab4e3d61544897304034ae8a5013f5f92ebdb240fca`. The additional evaluation reads the rest of the publisher's test split directly from that archive, skips source stems already in the earlier sample, deduplicates by source stem within this set, and skips byte-identical copies of previously loaded images. Identical vehicles with different filenames and overlap with upstream pretraining remain possible. The traffic test reserves all frames from one recording. Adjacent frames within it are correlated. [IURS NPDS v1, Talaviya et al., CC BY 4.0](https://data.mendeley.com/datasets/sxrnr7hwtk/1) · [Indian road-video dataset](https://www.kaggle.com/datasets/deepakat002/indian-vehicle-number-plate-yolo-annotation)

### Measured results

| Candidate | Selected minimum score | Mean validation F1 |
|---|---:|---:|
| YOLOv9-S, 608 px | 0.55 | 0.951 |
| RT-DETRv2 R18, 640 px | 0.10 | 0.933 |
| YOLOv9-Tiny, 640 px | 0.40 | 0.816 |

On the 553 additional IURS photos, the selected YOLOv9-S matched 472 of 579 labeled plates with 27 extra boxes (94.6% precision, 81.5% recall, F1 0.876). This group was evaluated after selecting the model and threshold. It comes from the same publisher as the IURS validation data.

One-to-one matching uses intersection-over-union of at least 0.50. On the 40 local test photos, the new whole-frame detector matched 60 of 85 annotations with 3 extra predictions (95.2% precision and 70.6% recall). On the original 138-image IURS test sample it matched 126 of 154 with 17 extra predictions (88.1% precision and 81.8% recall). The balanced HRNet matched 43 and 60 on the same two sets, with 52 and 51 extra predictions respectively. Across the third traffic video, the median annotated plate is about 69 by 36 pixels in a 1920 by 1080 frame. Resizing a full frame to the detector input shrinks a plate of that height to about 11 pixels.

For OCR, the CCT-S v2 global reader uses its released ten-character Latin-alphabet configuration. A suggestion must pass the Indian registration parser with minimum slot confidence of 0.75. Across the 20 photos with text annotations the CLI returned 6 exact registrations, 0 wrong suggestions and missed 18 of the 24 distinct photo/registration pairs. Balanced HRNet with PaddleOCR returned 1 exact and 1 wrong under the same at-most-one-suggestion policy. The set has no verified separate benchmark for Marathi script or decorative plates. [CCT-S v2 reader](https://github.com/ankandrew/fast-plate-ocr)

The optional `--road-scene` mode scans the full frame and two overlapping crops on wide images. The two development videos selected a 0.55 cutoff for this mode. On the reserved third recording it matched 36 of 84 plates, missed 48, and returned 21 extra detections. The default photo mode matched 24 and returned 9 extra detections. The earlier balanced HRNet matched zero and returned one extra detection. The road-mode recall of 42.9% leaves a substantial gap for distant traffic plates.

### Run the benchmarks

Run from the project root using the experimental environment with the earlier split and benchmark dependencies described below. The production CLI uses only the separate ONNX requirements. The command below reads the existing `iurs-sample.json`, `deepak.zip`, full `iurs.zip` and archived local split.

```powershell
$modelsDir = "$env:LOCALAPPDATA/vns-onnx-plates"
$runner = "$env:LOCALAPPDATA/vns-plate-experiment/.venv/Scripts/python.exe"
$publicData = "$env:LOCALAPPDATA/vns-public-plates"
$oldSplit = "$env:LOCALAPPDATA/vns-detector-balanced"
& $runner -m pip install onnxruntime==1.23.2
& $runner plate_recognition/fetch_onnx.py --benchmark
# On another machine, obtain the full ZIP from the publisher as well as the sample.
# curl.exe -fL "https://data.mendeley.com/public-files/datasets/sxrnr7hwtk/files/dbdc1d8c-8e79-464e-920d-6e298b31bcc7/file_downloaded" -o "$publicData/iurs.zip"
& $runner plate_recognition/benchmark_onnx.py $publicData $oldSplit --output "$modelsDir/benchmark-all.json"
& $runner plate_recognition/benchmark_onnx.py $publicData $oldSplit --road-scenes --output "$modelsDir/benchmark-road-tuned.json"
```

## Earlier HRNet and Paddle experiments

The transcription subset in `datasets/plate-transcriptions` contains 25 labeled boxes from 20 photos. The larger `datasets/plate-localization` contains localization boxes. Those boxes alone cannot tell us whether a registration string is correct. None of its images were given automatic text labels for training.

## Recognition on annotated crops

A match requires the entire registration to agree after removing punctuation and spaces and normalizing case. Leading zeros count. All 25 annotations count, including partial or unsupported strings. A wrong suggestion and an abstention are counted separately.

| Reader | Exact | Wrong suggestion | Abstained |
|---|---:|---:|---:|
| Original PaddleOCR workflow | 9 | 1 | 15 |
| PaddleOCR single-line recognizer on the supplied crop | 5 | 0 | 20 |
| Published Indian_LPR LPRNet | 3 | 2 | 20 |
| LPRNet fine-tuned on generated plates | 2 | 3 | 20 |
| LPRNet fine-tuned on real crops, evaluated out of fold | 2 | 5 | 18 |

Use `--cropped` for a single-row plate already cropped by a person or detector. Its low coverage (5 of 25) makes confirmation or manual entry important. Zero observed wrong suggestions on this sample does not establish an error rate of zero.

Three images have EXIF orientation 6. The XML coordinates use their displayed dimensions. The table above uses crops taken after applying that rotation.

## Recognition on whole vehicle photos

Across the same 20 photos, one registration appears twice in one image. Scoring a set of strings per photo gives 24 distinct photo-registration pairs. Full-photo scores measure whether a string was found anywhere in the correct photo. They do not measure bounding-box accuracy. The baseline emits at most one accepted suggestion per photo. The detector experiments accept up to one per detected region.

| Pipeline | Exact registrations found | Wrong suggestions | Missed registrations |
|---|---:|---:|---:|
| PaddleOCR on whole photos | 4 | 0 | 20 |
| HRNet plate localization, enlarged crop, PaddleOCR | 6 | 0 | 18 |
| Same localization, original LPRNet reader | 2 | 2 | 22 |

The HRNet experiment limits the detector input to 1280 pixels on the long side, extracts padded rectangular crops from its mask, and doubles crop dimensions for PaddleOCR. These are local inference settings. The single-photo `--hybrid-only` mode returns candidates for confirmation and marks multiple qualifying readings ambiguous.

## Training and selection

- **Synthetic training.** Generated fresh registration strings and varied fonts, spacing, plate colour, rotation and blur. Training excluded all validation strings. Validation used 96 fixed synthetic examples. A first attempt updating only the output layer did not improve on the original 3 exact validation matches. Updating the last convolution and output layer reached 18 exact matches at step 270 of 300. That checkpoint produced two real exact matches versus three for the original. It is saved locally for experimentation.
- **Real-data training.** Used five deterministic folds. Crops sharing a photo or normalized registration were assigned to the same group, giving 20 groups. Only the output layer was updated, with mild contrast and brightness variation. Each scored prediction came from a model that did not train on that group. The result failed the selection rule of more exact reads with no increase in wrong suggestions, so this trial did not export a replacement.
- **Limits.** These are development comparisons. The real dataset was inspected in previous work and is too small to certify generalization. Vehicle overlap with upstream pretraining is unknown. Exact scores are not measured separately for decorative plates or Marathi. Collect independently transcribed plates and keep a fresh set of vehicles and capture sessions for final evaluation.

## Reproduce on this workstation

The experimental runner uses Python 3.12, the existing standalone PaddleOCR environment, and locally installed CPU PyTorch 2.11.0. The external [Indian_LPR checkout](https://github.com/sanchit2843/Indian_LPR/tree/43b6c37f1773741c7fae81681c4f4158d8be7c34) is in the user's local application data directory. From the VNS repository root:

```powershell
$runner = "$env:LOCALAPPDATA/vns-plate-experiment/.venv/Scripts/python.exe"
$models = "$env:LOCALAPPDATA/vns-indian-lpr"
& $runner plate_recognition/compare_photos.py $models datasets/plate-transcriptions --crops
& $runner plate_recognition/compare_photos.py $models datasets/plate-transcriptions
& $runner plate_recognition/compare_photos.py $models "C:/path/to/vehicle.jpg"
& $runner plate_recognition/compare_photos.py $models "C:/path/to/vehicle.jpg" --hybrid-only
& $runner plate_recognition/tune_lpr.py $models datasets/plate-transcriptions "$models/lpr-selected.pth"
& $runner plate_recognition/tune_lpr.py $models datasets/plate-transcriptions "$models/lpr-real.pth" --grouped-real
```

Pass `--checkpoint "$models/lpr-selected.pth"` to the comparison command to try the synthetic checkpoint. On another machine use a standalone Python 3.12 environment containing the OCR requirements and PyTorch, and pass a checkout of the linked revision. The synthetic renderer uses Windows Arial and Consolas fonts.

## Training on the larger archive

`train_detector.py` uses the plate boxes in `datasets/plate-localization` to fine-tune HRNet's segmentation decoder. It freezes the pretrained encoder, samples feature pixels from each training image, and chooses the decoder checkpoint and mask threshold using validation images. Byte-identical files are collapsed. Perceptual hashes keep visually similar images in the same split. Vehicle and capture-session IDs were unavailable, so some related images may remain across splits.

The archive contains a mixture of JPG vehicle photos and PNG images with plate boxes covering much of the frame. The balanced training run samples both formats and selects operating settings on the JPG validation subset because the deployment input is a vehicle photo. Evaluation matches boxes one-to-one at 0.5 intersection over union. Test images do not participate in training, checkpoint selection, or threshold selection.

The split used 773 training images, 110 validation images, and 219 test images from 1,098 groups. An initial run without format balancing found many more boxes but reached only 17.0% precision on the mixed test split. The balanced run selected epoch 5 with a 0.90 mask threshold and minimum contour area of 1,000 pixels at 448 × 448. On 40 held-out JPG photos containing 85 labeled plates, the original checkpoint matched 17 plates with 35 unmatched predictions. The balanced checkpoint matched 43 plates with 52 unmatched predictions. Precision rose from 32.7% to 45.3%, recall from 20.0% to 50.6%, and F1 from 0.248 to 0.478. Both were evaluated at the same input resolution, with the baseline retaining its fixed mask and contour settings.

On the remaining 179 held-out images, the balanced checkpoint matched 94 plates and made 203 unmatched predictions. The original checkpoint matched none and produced no predictions in that subset. These are localization scores. Registration accuracy still needs verified transcripts.

On the earlier archive's 47 photos and 52 boxes, the original full-photo pipeline matched 22 boxes and made 25 unmatched predictions. The new checkpoint matched 20 boxes and made 9 unmatched predictions. Precision rose from 46.8% to 69.0%, and recall fell from 42.3% to 38.5%. For this cross-archive check each pipeline used its actual inference settings, including the original's dynamic resize and the new model's fixed 448 × 448 input. The new checkpoint remains selectable with `--detector-checkpoint`.

```powershell
$run = "$env:LOCALAPPDATA/vns-detector-balanced"
& $runner plate_recognition/train_detector.py $models datasets/plate-localization $run
& $runner plate_recognition/compare_photos.py $models "C:/path/to/vehicle.jpg" --hybrid-only --detector-checkpoint "$run/plate-detector.pth"
```

The training command writes split membership and evaluation metrics beside the checkpoint. A separate local OCR labeling queue at `%LOCALAPPDATA%/vns-detector-large-archive/ocr-labeling` contains training-only vehicle crops and a blank `labels.csv` for verified transcriptions.

## Public Indian plate data

- [Indian License Plates with Labels by kedarsai](https://www.kaggle.com/datasets/kedarsai/indian-license-plates-with-labels), published as CC0. All 2,083 image files matched the contents of `datasets/plate-localization` by SHA-256, so this download added no training images.
- [Indian vehicle number plate YOLO annotation by deepakat002](https://www.kaggle.com/datasets/deepakat002/indian-vehicle-number-plate-yolo-annotation), published as CC0. Used 110 frames from two video sessions for training and reserved all 50 frames from the third for testing.
- [IURS NPDS v1 by Vihar Talaviya and colleagues](https://data.mendeley.com/datasets/sxrnr7hwtk/1), DOI 10.17632/sxrnr7hwtk.1, published under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Downloaded a bounded sample, converted COCO pixel boxes to normalized coordinates, removed exact duplicates, and kept one image per original filename stem after stripping the Roboflow export suffix. Test stems had priority over validation stems, and validation stems over training stems. This does not rule out visually similar copies with different names.

The combined fine-tune starts from the balanced HRNet detector and updates its decoder. It uses 127 vehicle photos from the original local training split and 231 new public training images. Checkpoint and detection settings are selected by mean F1 across the local-photo and IURS validation sets. Those settings are then evaluated at IoU 0.5 on the reserved local vehicle photos, IURS photos, and third traffic video. The local archives and the sources above provide bounding boxes for this run. PaddleOCR still supplies the characters in the hybrid.

```powershell
$downloads = "$env:LOCALAPPDATA/vns-public-plates"
$public = "$env:LOCALAPPDATA/vns-detector-public"
New-Item -ItemType Directory -Force $downloads | Out-Null
curl.exe -fLsS "https://www.kaggle.com/api/v1/datasets/download/kedarsai/indian-license-plates-with-labels" -o "$downloads/kedar.zip"
curl.exe -fLsS "https://www.kaggle.com/api/v1/datasets/download/deepakat002/indian-vehicle-number-plate-yolo-annotation" -o "$downloads/deepak.zip"
& $runner plate_recognition/fetch_iurs.py $downloads
& $runner plate_recognition/train_public_detector.py $models datasets/plate-localization $downloads "$run/plate-detector.pth" $public --iurs
& $runner plate_recognition/compare_photos.py $models "C:/path/to/vehicle.jpg" --hybrid-only --detector-checkpoint "$public/plate-detector.pth"
```

The download script reads selected ZIP ranges instead of fetching all 19,309 IURS images. The data and checkpoints are stored in local application data.

### Fine-tune results

Each cell gives matched boxes and unmatched predictions at IoU 0.5.

| Checkpoint | Local vehicle photos, 85 plates | IURS, 154 plates | Held-out video, 84 plates |
|---|---:|---:|---:|
| Balanced HRNet | 43 / 52 | 60 / 51 | 0 / 1 |
| Road-video-only fine-tune | 42 / 46 | — | 0 / 0 |
| Combined public-data fine-tune | 34 / 57 | 48 / 16 | 0 / 0 |

The combined fine-tune made fewer false detections on IURS, increasing precision from 54.1% to 75.0%, but recall dropped from 39.0% to 31.2%. It also performed worse on the local vehicle photos. Both public fine-tunes remain experimental. The public training data did not contain byte-identical copies of the earlier 47-photo archive in the checked IURS sample.

A separate validation run used the public IURS sample to compare the balanced checkpoint at 448, 672 and 896 pixels. The existing 448-pixel setting had the best mean F1 across the local and IURS validation subsets. The calibration script saved the metrics in `%LOCALAPPDATA%/vns-detector-public-calibrated/results.json`.

The end-to-end check used the CLI rule of selecting at most one confirmed-format suggestion per photo. On the 24 distinct photo–registration pairs in the earlier labeled archive, the balanced detector with PaddleOCR produced 1 exact read and 1 wrong suggestion. The video-only candidate produced 0 exact reads and 1 wrong suggestion. The combined candidate produced 2 exact reads and 0 wrong suggestions. This differs from the per-crop evaluation above, which allowed multiple accepted readings per photo. The combined checkpoint is available for experiment use. Its small exact-read gain does not justify replacing the balanced checkpoint given the weaker localization results.
