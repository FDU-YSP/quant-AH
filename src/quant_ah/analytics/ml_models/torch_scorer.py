from __future__ import annotations

import numpy as np
import pandas as pd

try:
    import torch
except ImportError:  # pragma: no cover - graceful NumPy fallback on ultra-lightweight hosts
    torch = None  # type: ignore[assignment]


class TorchTemporalScorer:
    """Lightweight deterministic temporal feature conv/attention scorer (PyTorch MPS/CUDA/CPU + NumPy fallback)."""

    _KERNEL_WEIGHTS = (-0.08, -0.04, 0.02, 0.08, 0.14, 0.22, 0.30, 0.36)

    def __init__(self) -> None:
        self._np_kernel = np.array(self._KERNEL_WEIGHTS, dtype=np.float32)
        if torch is not None:
            if torch.cuda.is_available():
                self.device = torch.device("cuda")
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                self.device = torch.device("mps")
            else:
                self.device = torch.device("cpu")
            # Fixed temporal momentum & volatility-adjusted Sharpe kernel (no random initialization drift)
            self.kernel = torch.tensor(
                [[list(self._KERNEL_WEIGHTS)]],
                dtype=torch.float32,
                device=self.device,
            )
        else:
            self.device = None
            self.kernel = None

    def score_bonus(self, df: pd.DataFrame) -> float:
        """Computes a [-6.0, +6.0] risk-adjusted temporal pattern bonus from recent 20 bars."""
        if len(df) < 12:
            return 0.0
        closes = df["close"].astype(float).tail(12).to_numpy()
        rets = np.diff(closes) / np.maximum(closes[:-1], 1e-4)
        vol = float(np.std(rets)) + 1e-4
        norm_rets = np.clip(rets / vol, -3.0, 3.0)

        if torch is not None and self.kernel is not None and self.device is not None:
            with torch.no_grad():
                x = torch.tensor(norm_rets, dtype=torch.float32, device=self.device).view(1, 1, -1)
                conv_out = torch.nn.functional.conv1d(x, self.kernel)
                activated = torch.tanh(conv_out.mean()).item()
            return round(float(activated * 6.0), 2)

        # Exact mathematical equivalent via 1D cross-correlation when running without PyTorch
        valid_len = len(norm_rets) - len(self._np_kernel) + 1
        conv_vals = np.array(
            [float(np.dot(norm_rets[i : i + len(self._np_kernel)], self._np_kernel)) for i in range(valid_len)],
            dtype=np.float32,
        )
        activated = float(np.tanh(conv_vals.mean()))
        return round(activated * 6.0, 2)
