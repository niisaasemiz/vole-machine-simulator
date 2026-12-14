import re
from typing import Dict, List, Optional, Tuple


class MemoryLoadError(Exception):
    """Program dosyasında geçersiz satırlar bulunduğunda fırlatılır."""

    def __init__(self, invalid_lines: List[int]):
        self.invalid_lines = invalid_lines
        formatted = ", ".join(str(line_no) for line_no in invalid_lines)
        super().__init__(f"Hatalı satırlar: {formatted}")


class Memory:
    """256 adet 1 baytlık (00-FF) hücreden oluşan Vole belleği."""

    SIZE = 256
    LINE_PATTERN = re.compile(r"^\s*([0-9A-Fa-f]{2})\s*:\s*([0-9A-Fa-f]{2}|[0-9A-Fa-f]{4})\s*$")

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
        Program dosyasını okur.
        Her satır: ADDRESS: VALUE (; sonrası yorum).
        2 haneli VALUE -> 1 hücre; 4 haneli VALUE -> 2 hücre.
        Hatalı satır varsa tüm hatalı satır numaralarını listeler ve yüklemez.
        """
        self.cells = [0] * self.SIZE
        self.modified_addresses.clear()

        parsed_entries: List[Tuple[int, bytes]] = []
        invalid_lines: List[int] = []

        with open(filepath, "r", encoding="utf-8") as file:
            for line_no, raw_line in enumerate(file, start=1):
                code_part = raw_line.split(";", 1)[0].strip()
                if not code_part:
                    continue

                match = self.LINE_PATTERN.match(code_part)
                if not match:
                    invalid_lines.append(line_no)
                    continue

                addr_hex, val_hex = match.group(1), match.group(2)
                addr = int(addr_hex, 16)
                value_bytes = bytes.fromhex(val_hex)

                # 4 haneli değer (2 bayt) FF adresinde başlıyorsa 256 sınırını aşar
                if addr + len(value_bytes) > self.SIZE:
                    invalid_lines.append(line_no)
                    continue

                parsed_entries.append((addr, value_bytes))

        if invalid_lines:
            self.cells = [0] * self.SIZE
            self.modified_addresses.clear()
            raise MemoryLoadError(invalid_lines)

        for addr, value_bytes in parsed_entries:
            for offset, byte_val in enumerate(value_bytes):
                # İlk yüklemede belleğe yazılan hücreleri başlangıç durumu sayalım;
                # çalışma sırasında değişenleri final_state'te ayrıca takip edeceğiz.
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
    F komutundaki X moduna göre 1 baytlık (0-255) değeri biçimlendirir:
    X=0: iki onaltılık basamak
    X=1: işaretli onluk sayı (-128..127)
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
            result = float_decoder(byte_val)
            return str(result)
        # float8 modülü bağlanana kadar yedek gösterim
        return f"{byte_val:08b}"

    return f"INVALID OUTPUT MODE {mode_nibble:X}"
