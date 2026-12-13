"""VOLE machine simulator - Role B: CPU core.

Implements the Role B CPU core and its trace formatter.

Role A / Role C instructions can be connected through extension handlers.
The disassembler includes the video-confirmed display forms for opcodes
2, 3 and F, but execution of those instructions still requires handlers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Union

MemoryLike = Union[List[int], bytearray]
ExtensionHandler = Callable[["CPU", int], Optional[str]]


@dataclass
class RunResult:
    """Summary returned by CPU.run()."""
    reason: str
    steps: int
    pc: int
    outputs: List[str] = field(default_factory=list)
    trace: List[str] = field(default_factory=list)
    error: Optional[str] = None


class CPU:
    REGISTER_COUNT = 16
    MEMORY_SIZE = 256
    STEP_LIMIT = 1000

    def __init__(
        self,
        memory: Optional[MemoryLike] = None,
        *,
        extension_handlers: Optional[Dict[int, ExtensionHandler]] = None,
    ) -> None:
        self.memory: MemoryLike = memory if memory is not None else [0] * self.MEMORY_SIZE
        if len(self.memory) != self.MEMORY_SIZE:
            raise ValueError("Memory must contain exactly 256 byte cells.")
        self.registers: List[int] = [0] * self.REGISTER_COUNT
        self.pc = 0
        self.ir = 0
        self.halted = False
        self.halt_reason: Optional[str] = None
        self.outputs: List[str] = []
        self.trace_lines: List[str] = []
        self.step_count = 0
        self.extension_handlers = extension_handlers or {}
        self._current_instruction_address = 0

    @staticmethod
    def _byte(value: int) -> int:
        return value & 0xFF

    def reset(self) -> None:
        """Reset CPU state, keeping the loaded program in memory."""
        self.registers = [0] * self.REGISTER_COUNT
        self.pc = 0
        self.ir = 0
        self.halted = False
        self.halt_reason = None
        self.outputs = []
        self.trace_lines = []
        self.step_count = 0
        self._current_instruction_address = 0

    def _read_byte(self, address: int) -> int:
        return int(self.memory[address & 0xFF]) & 0xFF

    def _write_register(self, index: int, value: int) -> None:
        self.registers[index & 0x0F] = value & 0xFF

    def fetch(self) -> int:
        """Fetch a 2-byte instruction and advance PC to the next byte address."""
        high = self._read_byte(self.pc)
        low = self._read_byte(self.pc + 1)
        self.ir = (high << 8) | low
        self.pc = (self.pc + 2) & 0xFF
        return self.ir

    @staticmethod
    def decode(instruction: int) -> tuple[int, int, int, int]:
        """Return the opcode and operand nibbles R, S and T."""
        return (
            (instruction >> 12) & 0xF,
            (instruction >> 8) & 0xF,
            (instruction >> 4) & 0xF,
            instruction & 0xF,
        )

    @staticmethod
    def disassemble(instruction: int) -> str:
        """Return a readable instruction description.

        LOAD, STORE and OUT descriptions below follow the supplied demo
        output. Their execution remains the responsibility of extension
        handlers supplied by the integrating roles.
        """
        op, r, s, t = CPU.decode(instruction)

        if op == 0x2:
            return f"LOAD R{r:X} <- {s:X}{t:X}"
        if op == 0x3:
            return f"STORE [{s:X}{t:X}] <- R{r:X}"
        if op == 0xF:
            output_modes = {
                0x0: "hex",
                0x1: "signed",
                0x2: "character",
                0x3: "float",
            }
            mode = output_modes.get((s << 4) | t)
            if mode is not None:
                return f"OUT R{r:X} as {mode}"

        descriptions = {
            0x4: f"MOVE R{s:X} -> R{t:X}",
            0x5: f"ADD R{r:X} <- R{s:X} + R{t:X}",
            0x7: f"OR R{r:X} <- R{s:X} OR R{t:X}",
            0x8: f"AND R{r:X} <- R{s:X} AND R{t:X}",
            0x9: f"XOR R{r:X} <- R{s:X} XOR R{t:X}",
            0xA: f"ROTATE R{r:X} right by {t} bit(s)",
            0xB: f"JUMP to {s:X}{t:X} if R{r:X} == R0",
            0xC: "HALT",
        }
        return descriptions.get(op, f"INVALID OPCODE {op:X}")

    @staticmethod
    def _format_trace_row(
        step: int, address: int, instruction: int,
        description: str, effect: str
    ) -> str:
        """Format one row using the demo's whitespace-aligned columns."""
        return (
            f"{step:>4} {address:02X} {instruction:04X}  "
            f"{description:<23} {effect}"
        )

    def _execute(self, instruction: int) -> str:
        op, r, s, t = self.decode(instruction)

        if op == 0x4:
            # Format 4 0 R S: copy register R into register S.
            self._write_register(t, self.registers[s])
            return f"R{t:X}={self.registers[t]:02X}"

        if op == 0x5:
            # Add as 8-bit two's-complement values; retain only the low 8 bits.
            left = self.registers[s]
            right = self.registers[t]
            total = left + right
            result = total & 0xFF

            signed_left = left if left < 0x80 else left - 0x100
            signed_right = right if right < 0x80 else right - 0x100
            signed_total = signed_left + signed_right
            overflow = signed_total < -128 or signed_total > 127

            self._write_register(r, result)
            suffix = " | SIGNED OVERFLOW" if overflow else ""
            return f"R{r:X}={result:02X}{suffix}"

        if op == 0x7:
            self._write_register(r, self.registers[s] | self.registers[t])
            return f"R{r:X}={self.registers[r]:02X}"

        if op == 0x8:
            self._write_register(r, self.registers[s] & self.registers[t])
            return f"R{r:X}={self.registers[r]:02X}"

        if op == 0x9:
            self._write_register(r, self.registers[s] ^ self.registers[t])
            return f"R{r:X}={self.registers[r]:02X}"

        if op == 0xA:
            # Circular right rotation over exactly 8 bits.
            value = self.registers[r]
            count = t % 8
            if count:
                value = ((value >> count) | (value << (8 - count))) & 0xFF
            self._write_register(r, value)
            return f"R{r:X}={value:02X}"

        if op == 0xB:
            # B0XY is unconditional because R0 is always equal to itself.
            if self.registers[r] == self.registers[0]:
                target = (s << 4) | t
                self.pc = target
                return f"JUMP TAKEN | PC={target:02X}"
            return "JUMP NOT TAKEN"

        if op == 0xC:
            # The specification says every opcode-C instruction halts.
            self.halted = True
            self.halt_reason = "HALT"
            # Report the address of the HALT instruction, not the next one.
            self.pc = self._current_instruction_address
            # HALT has no EFFECT text in the supplied demo trace.
            return ""

        handler = self.extension_handlers.get(op)
        if handler is not None:
            detail = handler(self, instruction)
            return detail or "EXTENSION"

        # Invalid instructions stop cleanly and report the instruction address.
        message = f"INVALID INSTRUCTION at PC={self._current_instruction_address:02X}"
        self.halted = True
        self.halt_reason = message
        self.pc = self._current_instruction_address
        return message

    def step(self, trace: bool = False) -> str:
        """Fetch and execute one instruction."""
        if self.halted:
            return "CPU ALREADY HALTED"

        address = self.pc
        self._current_instruction_address = address
        instruction = self.fetch()
        description = self.disassemble(instruction)
        changes = self._execute(instruction)
        self.step_count += 1

        if trace:
            if not self.trace_lines:
                self.trace_lines.append(
                    f"{'STEP':>4} {'PC':<2} {'IR':<4} "
                    f"{'INSTRUCTION':<23} EFFECT"
                )

            effect = changes
            if self.halt_reason and self.halt_reason.startswith("INVALID INSTRUCTION"):
                effect = self.halt_reason

            self.trace_lines.append(
                self._format_trace_row(
                    self.step_count, address, instruction, description, effect
                )
            )

        return changes

    def run(
        self,
        *,
        start: int = 0,
        trace: bool = False,
        max_steps: int = STEP_LIMIT,
    ) -> RunResult:
        """Run until HALT, invalid instruction, or the step limit."""
        self.pc = start & 0xFF
        self.halted = False
        self.halt_reason = None
        self.step_count = 0
        self.outputs = []
        self.trace_lines = []
        error = None

        while not self.halted and self.step_count < max_steps:
            self.step(trace=trace)

        if self.halted:
            reason = self.halt_reason or "HALT"
            if reason.startswith("INVALID INSTRUCTION"):
                error = reason
        else:
            reason = "STEP LIMIT REACHED"

        return RunResult(
            reason=reason,
            steps=self.step_count,
            pc=self.pc,
            outputs=list(self.outputs),
            trace=list(self.trace_lines),
            error=error,
        )

    def final_state(self) -> str:
        """Return CPU registers and the final PC/IR for Role A's reporter."""
        registers = " ".join(
            f"R{index:X}={value:02X}"
            for index, value in enumerate(self.registers)
        )
        return f"PC={self.pc:02X} IR={self.ir:04X}\nREGISTERS: {registers}"


def words_to_memory(words: Dict[int, int]) -> List[int]:
    """Convert {even_byte_address: 16_bit_instruction} to 256-byte memory."""
    memory = [0] * CPU.MEMORY_SIZE
    for address, word in words.items():
        if not 0 <= address <= 0xFF or address % 2:
            raise ValueError(
                f"Instruction address must be an even byte address: {address}"
            )
        if not 0 <= word <= 0xFFFF:
            raise ValueError(f"Instruction must be a 16-bit value: {word}")
        memory[address] = (word >> 8) & 0xFF
        memory[(address + 1) & 0xFF] = word & 0xFF
    return memory
