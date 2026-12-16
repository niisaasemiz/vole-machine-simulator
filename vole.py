import argparse
import sys
from typing import List, Optional, Tuple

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
    parser = argparse.ArgumentParser(description="Vole-X Simulator")
    parser.add_argument("program", help="Makine programı dosyası (.txt)")
    parser.add_argument("--trace", action="store_true", help="Adım adım izleme çıktısı göster")
    parser.add_argument("--start", default="00", help="Başlangıç adresi (2 hex basamak, varsayılan: 00)")
    return parser.parse_args(argv)


def format_final_state(
    stop_line: str,
    registers: List[int],
    modified_cells: dict,
) -> List[str]:
    lines = [
        "FINAL STATE:",
        f"  {stop_line}",
    ]
    row1 = " ".join(f"R{i:X}={registers[i]:02X}" for i in range(8))
    row2 = " ".join(f"R{i:X}={registers[i]:02X}" for i in range(8, 16))
    lines.append(f"  {row1}")
    lines.append(f"  {row2}")

    if modified_cells:
        mem_str = " ".join(f"[{addr}]={val}" for addr, val in modified_cells.items())
        lines.append(f"  Changed memory: {mem_str}")
    else:
        lines.append("  Changed memory: none")
    return lines


class StandaloneRoleAExecutor:
    """
    Rol A'nın sorumlu olduğu 1, 2, 3, D, E, F ve C komutlarını çalıştırır.
    """

    def __init__(self, memory: Memory, start_pc: int, trace: bool = False) -> None:
        self.memory = memory
        self.registers: List[int] = [0] * 16
        self.pc: int = start_pc & 0xFF
        self.step_count: int = 0
        self.max_steps: int = 1000
        self.trace: bool = trace
        self.outputs: List[str] = []
        # (step, pc, ir, instruction_text, effect_text)
        self.trace_entries: List[Tuple[int, int, int, str, str]] = []
        self.stop_line: str = ""

    def run(self) -> None:
        while True:
            if self.step_count >= self.max_steps:
                self.stop_line = f"STEP LIMIT at PC={self.pc:02X} after {self.step_count} steps"
                break

            hi = self.memory.read_byte(self.pc)
            lo = self.memory.read_byte((self.pc + 1) & 0xFF)
            current_pc = self.pc
            ir = (hi << 8) | lo
            self.pc = (self.pc + 2) & 0xFF
            self.step_count += 1

            opcode = (ir >> 12) & 0xF
            r = (ir >> 8) & 0xF
            x = (ir >> 4) & 0xF
            y = ir & 0xF
            xy = (x << 4) | y
            s = x

            if opcode == 0x1:
                val = self.memory.read_byte(xy)
                self.registers[r] = val
                instr = f"LOAD R{r:X} <- [{xy:02X}]"
                effect = f"R{r:X}={val:02X}"
            elif opcode == 0x2:
                self.registers[r] = xy
                instr = f"LOAD R{r:X} <- .{xy:02X}"
                effect = f"R{r:X}={xy:02X}"
            elif opcode == 0x3:
                val = self.registers[r]
                self.memory.write_byte(xy, val, track_modified=True)
                instr = f"STORE [{xy:02X}] <- R{r:X}"
                effect = f"[{xy:02X}]={val:02X}"
            elif opcode == 0xD:
                addr = self.registers[s]
                val = self.memory.read_byte(addr)
                self.registers[r] = val
                instr = f"LOAD R{r:X} <- [R{s:X}]"
                effect = f"R{r:X}={val:02X}"
            elif opcode == 0xE:
                addr = self.registers[s]
                val = self.registers[r]
                self.memory.write_byte(addr, val, track_modified=True)
                instr = f"STORE [R{s:X}] <- R{r:X}"
                effect = f"[{addr:02X}]={val:02X}"
            elif opcode == 0xF:
                formatted = format_byte_output(self.registers[r], y, decode_float8)
                self.outputs.append(formatted)
                instr = f"OUT R{r:X} mode={y:X}"
                effect = f"output: {formatted}"
            elif opcode == 0xC:
                self.stop_line = f"HALT at PC={current_pc:02X} after {self.step_count} steps"
                if self.trace:
                    self.trace_entries.append((self.step_count, current_pc, ir, "HALT", ""))
                break
            else:
                self.stop_line = f"INVALID OP at PC={current_pc:02X} after {self.step_count} steps"
                if self.trace:
                    self.trace_entries.append(
                        (self.step_count, current_pc, ir, f"OP_{opcode:X} R{r:X},{x:X},{y:X}", "invalid")
                    )
                break

            if self.trace:
                self.trace_entries.append((self.step_count, current_pc, ir, instr, effect))

    def print_report(self) -> None:
        print("OUTPUT:")
        for line in self.outputs:
            print(line)

        if self.trace:
            print("TRACE:")
            print("  STEP PC IR   INSTRUCTION            EFFECT")
            for step, pc, ir, instr, effect in self.trace_entries:
                print(f"  {step:4d} {pc:02X} {ir:04X} {instr:<22} {effect}")

        for line in format_final_state(
            stop_line=self.stop_line,
            registers=self.registers,
            modified_cells=self.memory.get_modified_cells(),
        ):
            print(line)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    start_pc = parse_hex_byte(args.start)
    if start_pc is None:
        print(f"Invalid --start value: '{args.start}'", file=sys.stderr)
        return 1

    memory = Memory()
    try:
        memory.load_from_file(args.program)
    except OSError as exc:
        print(f"Error reading file: {exc}", file=sys.stderr)
        return 1
    except MemoryLoadError as exc:
        print(exc.format_report())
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
