"""
PyTorch LSTM Architecture for 1-24 Hour Hyperlocal AQI Forecasting.

Implements Equations (16)-(21) using a stacked 2-layer LSTM followed by a
linear regression head mapping the final hidden state to the 24-hour horizon.
"""

import torch
import torch.nn as nn


class LSTMForecaster(nn.Module):
    def __init__(self, input_size: int = 8, hidden_size: int = 64, num_layers: int = 2, output_horizons: int = 24, dropout: float = 0.2):
        super().__init__()
        self.lstm = nn.LSTM(
            input_size=input_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.fc = nn.Sequential(
            nn.Linear(hidden_size, 48),
            nn.ReLU(),
            nn.Linear(48, output_horizons),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.lstm(x)
        last_hidden = out[:, -1, :]
        return self.fc(last_hidden)
