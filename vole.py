import argparse
import sys
from typing import Any, List, Optional

from memory import Memory, MemoryLoadError, format_byte_output

try:
    from float8 import decode_float8  # type: ignore
except ImportError:
    decode_float8 = None

try:
    from cpu import CPU  # type: ignore
except ImportError:
    CPU = None


def parse_hex_byte(raw: str) -> Optional[int]:
    cleaned = raw.strip()
    if len(cleaned) != 2:
        return None
    try:
        return int(cleaned, 16) & 0xFF
    except ValueError:
        return None


def parse_args(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Vole Makinesi Simülatörü")
    parser.add_argument("program", help="Makine programı dosyası (.txt)")
    parser.add_argument("--trace", action="store_true", help="Adım adım izleme çıktısı göster")
    parser.add_argument("--start", default="00", help="Başlangıç adresi (2 hex basamak, varsayılan: 00)")
    return parser.parse_args(argv)


class StandaloneRoleAExecutor:
    """
    Rol A'nın sorumlu olduğu 1, 2, 3, D, E, F komutlarını tek başına test etmek
    için hafif yürütücü. Tam simülasyonda cpu.py devralır.
    """

    def __init__(self, memory: Memory, start_pc: int, trace: bool = False) -> None:
        self.memory = memory
        self.registers: List[int] = [0] * 16
        self.pc: int = start_pc & 0xFF
        self.ir: int = 0
        self.step_count: int = 0
        self.max_steps: int = 1000
        self.trace: bool = trace
        self.outputs: List[str] = []
        self.trace_lines: List[str] = []
        self.stop_reason: str = "HALT"

    def run(self) -> None:
        while True:
            if self.step_count >= self.max_steps:
                self.stop_reason = f"STEP LIMIT REACHED at PC={self.pc:02X}"
                break

            hi = self.memory.read_byte(self.pc)
            lo = self.memory.read_byte((self.pc + 1) & 0xFF)
            current_pc = self.pc
            self.ir = (hi << 8) | lo
            self.pc = (self.pc + 2) & 0xFF
            self.step_count += 1

            opcode = (self.ir >> 12) & 0xF
            r = (self.ir >> 8) & 0xF
            x = (self.ir >> 4) & 0xF
            y = self.ir & 0xF
            xy = (x << 4) | y
            s = x
            t = y

            change_desc = "none"
            disasm = f"OP_{opcode:X} R{r:X},{x:X},{y:X}"

            if opcode == 0x1:
                val = self.memory.read_byte(xy)
                self.registers[r] = val
                disasm = f"LOAD R{r:X} <- [{xy:02X}]"
                change_desc = f"R{r:X}={val:02X}"
            elif opcode == 0x2:
                self.registers[r] = xy
                disasm = f"LOAD R{r:X} <- {xy:02X}"
                change_desc = f"R{r:X}={xy:02X}"
            elif opcode == 0x3:
                val = self.registers[r]
                self.memory.write_byte(xy, val, track_modified=True)
                disasm = f"STORE [{xy:02X}] <- R{r:X}"
                change_desc = f"[{xy:02X}]={val:02X}"
            elif opcode == 0xD:
                addr = self.registers[s]
                val = self.memory.read_byte(addr)
                self.registers[r] = val
                disasm = f"LOAD R{r:X} <- [R{s:X}={addr:02X}]"
                change_desc = f"R{r:X}={val:02X}"
            elif opcode == 0xE:
                addr = self.registers[s]
                val = self.registers[r]
                self.memory.write_byte(addr, val, track_modified=True)
                disasm = f"STORE [R{s:X}={addr:02X}] <- R{r:X}"
                change_desc = f"[{addr:02X}]={val:02X}"
            elif opcode == 0xF:
                formatted = format_byte_output(self.registers[r], y, decode_float8)
                self.outputs.append(formatted)
                disasm = f"OUTPUT R{r:X} mode={y:X}"
                change_desc = f"OUT='{formatted}'"
            elif opcode == 0xC:
                self.stop_reason = f"HALT at PC={current_pc:02X}"
                disasm = "HALT"
                if self.trace:
                    self.trace_lines.append(
                        f"Step {self.step_count}: PC={current_pc:02X} IR={self.ir:04X} | {disasm} | {change_desc}"
                    )
                break
            else:
                self.stop_reason = f"INVALID INSTRUCTION at PC={current_pc:02X}"
                if self.trace:
                    self.trace_lines.append(
                        f"Step {self.step_count}: PC={current_pc:02X} IR={self.ir:04X} | {disasm} | {self.stop_reason}"
                    )
                break

            if self.trace:
                self.trace_lines.append(
                    f"Step {self.step_count}: PC={current_pc:02X} IR={self.ir:04X} | {disasm} | {change_desc}"
                )

    def print_report(self) -> None:
        print("OUTPUT:")
        for line in self.outputs:
            print(line)

        if self.trace:
            print("TRACE:")
            for line in self.trace_lines:
                print(line)

        print("FINAL STATE:")
        print(f"Stop: {self.stop_reason}")
        reg_str = " ".join(f"R{i:X}={val:02X}" for i, val in enumerate(self.registers))
        print(f"Registers: {reg_str}")
        modified = self.memory.get_modified_cells()
        if modified:
            mem_str = " ".join(f"[{addr}]={val}" for addr, val in modified.items())
            print(f"Modified Memory: {mem_str}")
        else:
            print("Modified Memory: none")


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    start_pc = parse_hex_byte(args.start)
    if start_pc is None:
        print(f"Geçersiz --start değeri: {args.start}", file=sys.stderr)
        return 1

    memory = Memory()
    try:
        memory.load_from_file(args.program)
    except OSError as exc:
        print(f"Dosya okunamadı: {exc}", file=sys.stderr)
        return 1
    except MemoryLoadError as exc:
        print(str(exc))
        return 1

    if CPU is not None:
        cpu = CPU(memory=memory, start_pc=start_pc, trace=args.trace, float_decoder=decode_float8)
        cpu.run()
        cpu.print_report()
    else:
        runner = StandaloneRoleAExecutor(memory=memory, start_pc=start_pc, trace=args.trace)
        runner.run()
        runner.print_report()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
