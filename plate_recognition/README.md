# VNS plate recognition

## Detect and read plates in a vehicle photo

`detect.py` finds plate boxes and suggests an Indian registration from each crop. The default models run on CPU through ONNX Runtime. Run these commands from the VNS repository root on Windows. This machine already has the environment and weights.

```powershell
$python = "$env:LOCALAPPDATA/vns-onnx-plates/.venv/Scripts/python.exe"
& $python plate_recognition/detect.py "C:/path/to/vehicle.jpg"
```

Add `--detect-only` for localization only, or `--annotated boxes.jpg` to save a marked-up copy. The JSON gives each box as `[left, top, right, bottom]` in displayed image pixels. Each detection has its own registration result. The top-level plate is populated when exactly one distinct registration passes the format and OCR confidence checks.

For a wide traffic-camera photo, add `--road-scene`. The detector also scans overlapping views at higher detail and merges duplicate boxes. This can find more distant plates and can produce more false detections. Use the default for ordinary vehicle photos.

An accepted `MH05 AZ 0425` returns `Maharashtra`, `MH05`, and `Kalyan`. Office names cover the 60 Maharashtra codes in the state directory. Other supported states return the prefix and state name with a null office. Bharat-series registrations do not encode a state or office. These values are suggestions for the user to confirm before entering in VNS. [Maharashtra Motor Vehicle Department office directory](https://transport.maharashtra.gov.in/1203/Organization-Structure)

The CCT reader supports up to ten Latin letters and digits. Fully Devanagari plates, longer registrations, and ambiguous decorative characters need manual review. Detection can still return their boxes. See the [measured results](EXPERIMENT.md#onnx-plate-detector) for localization and whole-registration accuracy.

### Set up another workstation

```powershell
$dir = "$env:LOCALAPPDATA/vns-onnx-plates"
py -3.12 -m venv "$dir/.venv"
$python = "$dir/.venv/Scripts/python.exe"
& $python -m pip install -r plate_recognition/requirements-onnx.txt
& $python plate_recognition/fetch_onnx.py
```

The downloader verifies SHA-256 checksums. After setup, inference runs offline. The model sources are [Open Image Models](https://github.com/ankandrew/open-image-models) and [Fast Plate OCR](https://github.com/ankandrew/fast-plate-ocr).

## Alternative PaddleOCR command on Windows

From the repository root:

```powershell
py -3.12 -m venv plate_recognition/.venv
plate_recognition/.venv/Scripts/python.exe -m pip install -r plate_recognition/requirements.txt
plate_recognition/.venv/Scripts/python.exe plate_recognition/recognize.py "C:/path/to/plate.jpg"
```

For a plate with Devanagari digits and Latin registration letters, try the Marathi recognizer:

```powershell
plate_recognition/.venv/Scripts/python.exe plate_recognition/recognize.py "C:/path/to/plate.jpg" --devanagari
```

The first run of each OCR model downloads pretrained weights. Inference uses the local image. Use a photo with one visible, reasonably upright plate. If a full car photo fails, crop around the plate and try again. JPG, JPEG, PNG, and WEBP files are accepted.

Example JSON output:

```json
{
  "status": "candidate",
  "plate": "MH05 AZ 1234",
  "candidates": [{"plate": "MH05 AZ 1234", "ocr_score": 0.98}]
}
```

`candidate` means one supported reading passed the score threshold. `ambiguous` means multiple readings passed it. `low_confidence` means the model found a supported format below the threshold. `no_match` means none of the recognized text matched a supported format. Only `candidate` sets `plate`. Ask the user to confirm every suggestion. The score is the weakest OCR line score used for that reading. It is not a measured probability that the entire registration is correct. The default threshold of `0.75` is a starting point and can be adjusted with `--minimum-score`.

## What the model covers

For a tightly cropped, single-row plate, add `--cropped`. This sends the crop directly to the text recognizer. Use the default mode for a vehicle photo or a multi-row plate. See [the model comparison](EXPERIMENT.md) for measured results.

- Modern state registrations such as `MH05 AZ 1234` and Bharat-series registrations such as `24 BH 0123 A`.
- In `recognize.py`, PaddleOCR finds text regions and the parser checks registration formats, including registrations split into nearby fragments.
- Unicode decimal digits are normalized to ASCII. For example, OCR output `MH०५ AZ १२३४` becomes `MH05 AZ 1234`. If an exact state format match fails, the parser can also read `O` as `0` in the number fields while preserving `O` in letter fields. The parser leaves fully Devanagari registration letters and decorative lettering for manual entry.
- This is a pretrained baseline. A format match checks the shape of the number and does not establish that the registration exists or identify its owner.

## Evaluate before collecting training data

Build an evaluation set from photos the team has permission to use. Record the verified plate text separately from the OCR output. Include ordinary plates, two-row plates, mixed-script digits, angles, blur, glare, and photos with multiple plates or no plate. Measure exact plate match rate, wrong suggestions, and the share of photos requiring manual entry. Keep photos of the same plate or capture session together if you split the data for tuning and testing. Preserve an untouched test set for the final comparison.

If the largest source of errors is finding plates in wide photos, label plate boxes and evaluate a dedicated detector. If errors mainly occur on correctly localized plates, collect cropped plate images with verified transcriptions and evaluate a fine-tuned recognizer. For decorative or fully Devanagari letters, label only readings independently confirmed by the team and document which formats the system can safely normalize. Keep raw vehicle photos outside the repository.

Run format and candidate-selection tests:

```powershell
py -3.12 -m unittest discover -s plate_recognition -v
```

Model reference: [PaddleOCR PP-OCRv5 multilingual recognition](https://www.paddleocr.ai/v3.3.2/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html).
