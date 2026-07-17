from __future__ import annotations

from dataclasses import dataclass

from app.models import PidParams


@dataclass
class PidState:
    last_error: float = 0.0
    integral: float = 0.0
    output: float = 0.0
    integral_active: bool = False
    first_run: bool = True


class IntegralSeparationPid:
    """Position PID with integral separation and manual/auto tracking."""

    def __init__(self, params: PidParams) -> None:
        self.params = params
        self.state = PidState()

    def update_params(self, params: PidParams) -> None:
        if params.output_min > params.output_max:
            params.output_min, params.output_max = params.output_max, params.output_min
        self.params = params
        self.state.integral = self._clamp(self.state.integral)
        self.state.output = self._clamp(self.state.output)

    def reset(self, output: float = 0.0) -> None:
        self.state = PidState(output=self._clamp(output))

    def track_manual_output(self, manual_output: float, sp: float, pv: float) -> None:
        error = sp - pv
        proportional = self.params.kp * error
        self.state.integral = self._clamp(manual_output - proportional)
        self.state.last_error = error
        self.state.output = self._clamp(manual_output)
        self.state.first_run = False

    def compute(self, sp: float, pv: float) -> float:
        p = self.params
        error = sp - pv
        if self.state.first_run:
            self.state.last_error = error
            self.state.first_run = False

        proportional = p.kp * error
        if abs(error) <= p.integral_separation_threshold:
            self.state.integral_active = True
            self.state.integral += p.ki * p.sample_time_s * error
            self.state.integral = self._clamp(self.state.integral)
        else:
            self.state.integral_active = False

        derivative = p.kd * (error - self.state.last_error) / max(p.sample_time_s, 1e-6)
        output = proportional + self.state.integral + derivative
        output = self._clamp(output)

        self.state.last_error = error
        self.state.output = output
        return output

    def _clamp(self, value: float) -> float:
        return max(self.params.output_min, min(self.params.output_max, value))
