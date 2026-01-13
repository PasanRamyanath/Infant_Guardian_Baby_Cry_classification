import azure.functions as func
import logging
import json
import io
import tempfile
import os
import base64
from pathlib import Path

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)

_model = None
_config = None


def _get_env_int(name: str, default: int) -> int:
    try:
        value = os.environ.get(name)
        if value is None or value == "":
            return default
        return int(value)
    except Exception:
        return default


def _get_env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _get_service_account_info_from_env() -> dict | None:
    """Load a Google service account JSON from env.

    Prefer base64 to avoid newline issues in private keys.
    - FCM_SERVICE_ACCOUNT_B64: base64 encoded service-account JSON
    - FCM_SERVICE_ACCOUNT_JSON: raw JSON string
    """
    b64 = os.environ.get("FCM_SERVICE_ACCOUNT_B64")
    if b64:
        decoded = base64.b64decode(b64).decode("utf-8")
        return json.loads(decoded)

    raw = os.environ.get("FCM_SERVICE_ACCOUNT_JSON")
    if raw:
        return json.loads(raw)

    return None


def _get_service_account_info_from_file() -> dict | None:
    """Load service account JSON from disk (fallback for local/dev).

    Prefer using env (FCM_SERVICE_ACCOUNT_B64/FCM_SERVICE_ACCOUNT_JSON) in production.

    Supported:
    - FCM_SERVICE_ACCOUNT_PATH: explicit path to a service account JSON file
    - Otherwise: first match in the app folder for *-firebase-adminsdk-*.json or firebase-adminsdk-*.json
    """
    try:
        explicit_path = os.environ.get("FCM_SERVICE_ACCOUNT_PATH")
        if explicit_path:
            p = Path(explicit_path)
            if p.exists() and p.is_file():
                return json.loads(p.read_text(encoding="utf-8"))

        app_dir = Path(__file__).resolve().parent
        candidates = list(app_dir.glob("*-firebase-adminsdk-*.json")) + list(app_dir.glob("firebase-adminsdk-*.json"))
        for p in candidates:
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
    except Exception:
        return None

    return None


def _get_firebase_project_id_fallback() -> str | None:
    """Try to read Firebase project_id from google-services.json (client config).

    This is a convenience fallback. Server auth still requires a service account.
    """
    try:
        p = Path(__file__).resolve().parent / "google-services.json"
        if not p.exists():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        return data.get("project_info", {}).get("project_id")
    except Exception:
        return None


def send_fcm_message(result: dict) -> tuple[int, str] | None:
    """Send the inference result to Firebase Cloud Messaging (HTTP v1).

    Targets:
    - FCM_TARGET_TOKEN: sends to a single device token
    - FCM_TOPIC: sends to a topic (recommended for multi-device)

    If both are set, token wins.
    """
    if not _get_env_bool("FCM_ENABLED", default=True):
        return None

    service_account_info = _get_service_account_info_from_env() or _get_service_account_info_from_file()
    if not service_account_info:
        logging.warning("FCM not configured: missing FCM_SERVICE_ACCOUNT_B64/FCM_SERVICE_ACCOUNT_JSON")
        return None

    try:
        import requests
        from google.oauth2 import service_account
        from google.auth.transport.requests import Request
    except Exception as e:
        raise ImportError(
            "FCM requires 'google-auth' and 'requests'. "
            "Add them to requirements.txt. "
            f"Original import error: {e}"
        )

    project_id = (
        service_account_info.get("project_id")
        or os.environ.get("FCM_PROJECT_ID")
        or _get_firebase_project_id_fallback()
    )
    if not project_id:
        logging.warning("FCM not configured: missing project_id in service account and FCM_PROJECT_ID")
        return None

    creds = service_account.Credentials.from_service_account_info(service_account_info)
    scoped = creds.with_scopes(["https://www.googleapis.com/auth/firebase.messaging"])
    scoped.refresh(Request())
    access_token = scoped.token

    target_token = os.environ.get("FCM_TARGET_TOKEN")
    topic = os.environ.get("FCM_TOPIC")
    if not target_token and not topic:
        logging.warning("FCM not configured: set FCM_TARGET_TOKEN or FCM_TOPIC")
        return None

    title = os.environ.get("FCM_NOTIFICATION_TITLE", "InfantGuardian")
    # Dynamic body with prediction result (more useful than static text)
    prediction = result.get("prediction", "unknown")
    confidence = result.get("confidence", 0)
    default_body = f"Baby is {prediction} ({confidence:.0%} confidence)"
    body = os.environ.get("FCM_NOTIFICATION_BODY") or default_body

    message: dict = {
        "message": {
            "notification": {
                "title": title,
                "body": body,
            },
            "data": {
                "prediction": str(prediction),
                "confidence": str(confidence),
                "probs": json.dumps(result.get("probs", [])),
            },
        }
    }

    if target_token:
        message["message"]["token"] = target_token
        logging.info("FCM target: token (first 20 chars): %s...", target_token[:20] if len(target_token) > 20 else target_token)
    else:
        message["message"]["topic"] = topic
        logging.info("FCM target: topic=%s", topic)

    url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    logging.info("FCM sending to project=%s", project_id)
    resp = requests.post(url, headers=headers, json=message, timeout=10)
    logging.info("FCM send status=%s body=%s", resp.status_code, resp.text[:200] if resp.text else "(empty)")
    # Return body for troubleshooting (small). Do not raise to avoid breaking inference flow.
    return resp.status_code, resp.text


def get_config():
    global _config
    if _config is not None:
        return _config

    class Config:
        CLASSES = ['awake', 'diaper', 'hug', 'hungry', 'sleepy', 'uncomfortable']
        NUM_CLASSES = 6
        SAMPLE_RATE = 16000
        # ESP32 sends 10s clips. Keep this configurable in case the model was trained on a different window.
        DURATION = _get_env_int("AUDIO_DURATION_SEC", 10)
        MAX_LENGTH = SAMPLE_RATE * DURATION
        N_MELS = 128
        N_FFT = 2048
        HOP_LENGTH = 512
        F_MIN = 20
        F_MAX = 8000
        BACKBONE = 'tf_efficientnetv2_s'

    _config = Config()
    return _config


def load_model():
    global _model
    if _model is not None:
        return _model

    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    import timm

    config = get_config()

    class GeM(nn.Module):
        def __init__(self, p=3.0, eps=1e-6):
            super().__init__()
            self.p = nn.Parameter(torch.ones(1) * p)
            self.eps = eps

        def forward(self, x):
            return F.adaptive_avg_pool2d(x.clamp(min=self.eps).pow(self.p), 1).pow(1.0 / self.p).flatten(1)

    class SpectrogramModel(nn.Module):
        def __init__(self, backbone_name, num_classes):
            super().__init__()
            self.backbone = timm.create_model(backbone_name, pretrained=False, num_classes=0, in_chans=3)
            with torch.no_grad():
                dummy = torch.randn(1, 3, 128, 157)
                self.feat_dim = self.backbone(dummy).shape[-1]

            self.gem = GeM(p=3.0)
            self.classifier = nn.Sequential(
                nn.Linear(self.feat_dim, 512),
                nn.BatchNorm1d(512),
                nn.GELU(),
                nn.Dropout(0.4),
                nn.Linear(512, 256),
                nn.BatchNorm1d(256),
                nn.GELU(),
                nn.Dropout(0.3),
                nn.Linear(256, num_classes),
            )

        def forward(self, x):
            features = self.backbone(x)
            logits = self.classifier(features)
            return logits

    model = SpectrogramModel(config.BACKBONE, config.NUM_CLASSES)

    model_paths = [
        '/home/site/wwwroot/model_tf_efficientnetv2_s_fold4.pth',
        'model_tf_efficientnetv2_s_fold4.pth',
        os.path.join(os.path.dirname(__file__), 'model_tf_efficientnetv2_s_fold4.pth'),
    ]

    checkpoint = None
    for path in model_paths:
        if os.path.exists(path):
            logging.info(f"Loading model from {path}")
            checkpoint = torch.load(path, map_location='cpu')
            break

    if checkpoint is None:
        raise FileNotFoundError("Model file not found in any expected location")

    state_dict = checkpoint['model_state_dict']
    if any(k.startswith('module.') for k in state_dict.keys()):
        state_dict = {k.replace('module.', ''): v for k, v in state_dict.items()}

    model.load_state_dict(state_dict)
    model.eval()

    _model = model
    logging.info("Model loaded successfully")
    return _model


def preprocess_audio(file_bytes):
    import torch
    import torch.nn.functional as F
    try:
        import numpy as np
    except Exception as e:
        raise ImportError(
            "numpy is required for audio preprocessing but is not available. "
            "Ensure 'numpy' is present in requirements.txt and was installed during deployment. "
            f"Original import error: {e}"
        )

    config = get_config()

    waveform = None
    sr = None

    try:
        import torchaudio
        from torchaudio.functional import resample
        with tempfile.NamedTemporaryFile(delete=False, suffix='.wav') as tmp:
            tmp.write(file_bytes)
            tmp_path = tmp.name
        try:
            waveform, sr = torchaudio.load(tmp_path)
        finally:
            os.remove(tmp_path)
    except:
        try:
            import soundfile as sf
            data, sr = sf.read(io.BytesIO(file_bytes), dtype='float32')
            data = np.asarray(data)
            if data.ndim == 1:
                data = data[np.newaxis, :]
            else:
                data = data.T
            waveform = torch.from_numpy(data)
        except:
            try:
                import librosa
                data, sr = librosa.load(io.BytesIO(file_bytes), sr=None, mono=False)
                data = np.asarray(data)
                if data.ndim == 1:
                    data = data[np.newaxis, :]
                waveform = torch.from_numpy(data).float()
            except Exception as e:
                raise ValueError(f"Failed to load audio: {e}")

    if waveform.shape[0] > 1:
        waveform = waveform.mean(dim=0, keepdim=True)

    if sr != config.SAMPLE_RATE:
        try:
            from torchaudio.functional import resample
            waveform = resample(waveform, sr, config.SAMPLE_RATE)
        except:
            import librosa
            waveform = torch.from_numpy(
                librosa.resample(waveform.numpy(), orig_sr=sr, target_sr=config.SAMPLE_RATE)
            ).float()

    waveform = waveform / (waveform.abs().max() + 1e-8)

    length = waveform.shape[-1]
    if length < config.MAX_LENGTH:
        waveform = F.pad(waveform, (0, config.MAX_LENGTH - length))
    elif length > config.MAX_LENGTH:
        start = (length - config.MAX_LENGTH) // 2
        waveform = waveform[..., start:start + config.MAX_LENGTH]

    try:
        import torchaudio.transforms as T
        mel_transform = T.MelSpectrogram(
            sample_rate=config.SAMPLE_RATE,
            n_fft=config.N_FFT,
            hop_length=config.HOP_LENGTH,
            n_mels=config.N_MELS,
            f_min=config.F_MIN,
            f_max=config.F_MAX,
        )
        amplitude_to_db = T.AmplitudeToDB(top_db=80)

        mel = mel_transform(waveform)
        mel_db = amplitude_to_db(mel)
    except:
        import librosa
        mel = librosa.feature.melspectrogram(
            y=waveform.squeeze().numpy(),
            sr=config.SAMPLE_RATE,
            n_fft=config.N_FFT,
            hop_length=config.HOP_LENGTH,
            n_mels=config.N_MELS,
            fmin=config.F_MIN,
            fmax=config.F_MAX,
        )
        mel_db = librosa.power_to_db(mel, ref=np.max)
        mel_db = torch.from_numpy(mel_db).float().unsqueeze(0)

    mel_db = (mel_db - mel_db.mean()) / (mel_db.std() + 1e-8)

    spec = mel_db.repeat(3, 1, 1).unsqueeze(0)

    return spec


@app.route(route="predict", methods=["POST", "OPTIONS"])
def predict(req: func.HttpRequest) -> func.HttpResponse:
    logging.info('Prediction request received')

    def _cors_response(body: str, status_code: int = 200, content_type: str = "application/json"):
        headers = {
            'Content-Type': content_type,
            'Access-Control-Allow-Origin': '*',
            'Access-Control-Allow-Methods': 'GET,POST,OPTIONS',
            'Access-Control-Allow-Headers': 'Content-Type,Authorization',
        }
        return func.HttpResponse(body, status_code=status_code, headers=headers)

    if req.method == 'OPTIONS':
        return _cors_response('', status_code=204)

    try:
        file_data = None
        try:
            files = req.files
            if files and 'file' in files:
                file_data = files['file'].read()
        except:
            pass

        if file_data is None:
            file_data = req.get_body()

        if not file_data:
            return _cors_response(json.dumps({"error": "No file uploaded"}), status_code=400)

        model = load_model()
        config = get_config()

        import torch
        spec = preprocess_audio(file_data)

        with torch.no_grad():
            outputs = model(spec)
            probs = torch.softmax(outputs, dim=1).squeeze().numpy()

        pred_idx = int(probs.argmax())
        confidence = float(probs[pred_idx])

        result = {
            "prediction": config.CLASSES[pred_idx],
            "confidence": confidence,
            "probs": probs.tolist(),
        }

        # Best-effort push notification to the app via FCM. Do not store audio.
        try:
            send_fcm_message(result)
        except Exception:
            logging.exception("FCM send failed")

        return _cors_response(json.dumps(result), status_code=200)

    except Exception as e:
        logging.exception("Prediction failed")
        return _cors_response(json.dumps({"error": str(e)}), status_code=500)


@app.route(route="", methods=["GET"])
def index(req: func.HttpRequest) -> func.HttpResponse:
    html_path = os.path.join(os.path.dirname(__file__), 'static', 'index.html')

    try:
        with open(html_path, 'r', encoding='utf-8') as f:
            html_content = f.read()

        return func.HttpResponse(
            html_content,
            status_code=200,
            headers={
                'Content-Type': 'text/html',
                'Access-Control-Allow-Origin': '*',
            },
        )
    except FileNotFoundError:
        return func.HttpResponse(
            "<h1>Baby Cry Classifier API</h1><p>POST audio to /api/predict</p>",
            status_code=200,
            headers={
                'Content-Type': 'text/html',
                'Access-Control-Allow-Origin': '*',
            },
        )