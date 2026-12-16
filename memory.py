import re
from typing import Dict, List, Optional, Tuple


class LoadErrorItem:
    def __init__(self, line_no: int, message: str) -> None:
        self.line_no = line_no
        self.message = message

    def format_line(self) -> str:
        return f"  Line {self.line_no}: {self.message}"


class MemoryLoadError(Exception):
    """Program dosyasında geçersiz satırlar bulunduğunda fırlatılır."""

    def __init__(self, errors: List[LoadErrorItem]) -> None:
        self.errors = errors
        self.invalid_lines = [err.line_no for err in errors]
        super().__init__(self.format_report())

    def format_report(self) -> str:
        lines = ["LOAD ERRORS:"]
        for err in self.errors:
            lines.append(err.format_line())
        lines.append(f"{len(self.errors)} error(s) found. Program not run.")
        return "\n".join(lines)


class Memory:
    """256 adet 1 baytlık (00-FF) hücreden oluşan Vole belleği."""

    SIZE = 256
    ADDR_VALUE_RE = re.compile(r"^\s*([0-9A-Fa-f]+)\s*:\s*(.+?)\s*$")
    HEX_ONLY_RE = re.compile(r"^[0-9A-Fa-f]+$")

    def __init__(self) -> None:
        self.cells: List[int] = [0] * self.SIZE
        self.modified_addresses: set[int] = set()

    def read_byte(self, addr: int) -> int:
        return self.cells[addr & 0xFF]

    def write_byte(self, addr: int, value: int, track_modified: bool = True) -> None:
        normalized_addr = addr & 0xFF
        normalized_val = value & 0xFF
        self.cells[normalized_addr] = normalized_val
        if track_modified:
            self.modified_addresses.add(normalized_addr)

    def load_from_file(self, filepath: str) -> None:
        """
        Program dosyasını okur ve satır satır doğrular.
        Hatalı satır varsa hiçbir hücre yazmadan tüm hataları MemoryLoadError ile bildirir.
        """
        self.cells = [0] * self.SIZE
        self.modified_addresses.clear()

        parsed_entries: List[Tuple[int, bytes]] = []
        errors: List[LoadErrorItem] = []

        with open(filepath, "r", encoding="utf-8") as file:
            for line_no, raw_line in enumerate(file, start=1):
                code_part = raw_line.split(";", 1)[0].strip()
                if not code_part:
                    continue

                if ":" not in code_part:
                    errors.append(LoadErrorItem(line_no, f"missing ':' in '{code_part}'"))
                    continue

                match = self.ADDR_VALUE_RE.match(code_part)
                if not match:
                    errors.append(LoadErrorItem(line_no, f"invalid syntax in '{code_part}'"))
                    continue

                addr_raw, val_raw = match.group(1), match.group(2)

                if len(addr_raw) != 2 or not self.HEX_ONLY_RE.match(addr_raw):
                    errors.append(LoadErrorItem(line_no, f"invalid address '{code_part}'"))
                    continue

                if len(val_raw) not in (2, 4) or not self.HEX_ONLY_RE.match(val_raw):
                    errors.append(LoadErrorItem(line_no, f"invalid hex value '{code_part}'"))
                    continue

                addr = int(addr_raw, 16)
                value_bytes = bytes.fromhex(val_raw)

                if addr + len(value_bytes) > self.SIZE:
                    errors.append(LoadErrorItem(line_no, f"address out of range in '{code_part}'"))
                    continue

                parsed_entries.append((addr, value_bytes))

        if errors:
            self.cells = [0] * self.SIZE
            self.modified_addresses.clear()
            raise MemoryLoadError(errors)

        for addr, value_bytes in parsed_entries:
            for offset, byte_val in enumerate(value_bytes):
                self.cells[(addr + offset) & 0xFF] = byte_val

    def mark_modified(self, addr: int) -> None:
        self.modified_addresses.add(addr & 0xFF)

    def get_modified_cells(self) -> Dict[str, str]:
        return {
            f"{addr:02X}": f"{self.cells[addr]:02X}"
            for addr in sorted(self.modified_addresses)
        }


def format_byte_output(value: int, mode: int, float_decoder: Optional[object] = None) -> str:
    """
    F komutundaki X moduna göre 1 baytlık değeri biçimlendirir:
    X=0: iki hex basamak
    X=1: işaretli onluk (-128..127)
    X=2: ASCII karakter
    X=3: kayan nokta değer
    """
    byte_val = value & 0xFF
    mode_nibble = mode & 0xF

    if mode_nibble == 0:
        return f"{byte_val:02X}"

    if mode_nibble == 1:
        signed_val = byte_val - 256 if byte_val >= 128 else byte_val
        return str(signed_val)

    if mode_nibble == 2:
        return chr(byte_val)

    if mode_nibble == 3:
        if callable(float_decoder):
            return str(float_decoder(byte_val))
        return f"{byte_val:08b}"

    return f"INVALID OUTPUT MODE {mode_nibble:X}"
