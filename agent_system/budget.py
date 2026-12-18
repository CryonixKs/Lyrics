from dataclasses import dataclass

@dataclass(frozen=True)
class Budget:
    max_calls: int = 1
    max_input_chars: int = 12_000
    max_output_tokens: int = 1_200

    def validate(self, *, calls: int, input_chars: int) -> None:
        if calls >= self.max_calls:
            raise RuntimeError("Agent call budget exhausted for this run.")
        if input_chars > self.max_input_chars:
            raise ValueError(f"Input too large ({input_chars} chars); limit is {self.max_input_chars}.")
