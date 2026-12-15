import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cpu import CPU, words_to_memory


class TestCPU(unittest.TestCase):
    def make_cpu(self, words):
        return CPU(words_to_memory(words))

    def test_move_copies_source_register_to_destination(self):
        cpu = self.make_cpu({0x00: 0x4012, 0x02: 0xC000})
        cpu.registers[1] = 0xAB
        result = cpu.run()
        self.assertEqual(result.reason, "HALT")
        self.assertEqual(cpu.registers[2], 0xAB)
        self.assertEqual(result.pc, 0x02)  # HALT is at address 02.

    def test_add_positive_signed_overflow(self):
        cpu = self.make_cpu({0x00: 0x5312, 0x02: 0xC000})
        cpu.registers[1] = 0x7F
        cpu.registers[2] = 0x01
        result = cpu.run(trace=True)
        self.assertEqual(cpu.registers[3], 0x80)
        self.assertIn("SIGNED OVERFLOW", "\n".join(result.trace))
        self.assertEqual(result.reason, "HALT")

    def test_add_negative_signed_overflow(self):
        cpu = self.make_cpu({0x00: 0x5312, 0x02: 0xC000})
        cpu.registers[1] = 0x80  # -128
        cpu.registers[2] = 0xFF  # -1
        result = cpu.run(trace=True)
        self.assertEqual(cpu.registers[3], 0x7F)
        self.assertIn("SIGNED OVERFLOW", "\n".join(result.trace))

    def test_twos_complement_addition_without_overflow(self):
        cpu = self.make_cpu({0x00: 0x5312, 0x02: 0xC000})
        cpu.registers[1] = 0xFF  # -1
        cpu.registers[2] = 0x01  # +1
        cpu.run()
        self.assertEqual(cpu.registers[3], 0x00)

    def test_or_and_xor(self):
        cpu = self.make_cpu({
            0x00: 0x7412,
            0x02: 0x8512,
            0x04: 0x9612,
            0x06: 0xC000,
        })
        cpu.registers[1] = 0b11001100
        cpu.registers[2] = 0b10101010
        cpu.run()
        self.assertEqual(cpu.registers[4], 0b11101110)
        self.assertEqual(cpu.registers[5], 0b10001000)
        self.assertEqual(cpu.registers[6], 0b01100110)

    def test_rotate_right(self):
        cpu = self.make_cpu({0x00: 0xA101, 0x02: 0xC000})
        cpu.registers[1] = 0b10000001
        cpu.run()
        self.assertEqual(cpu.registers[1], 0b11000000)

    def test_rotate_by_eight_is_unchanged(self):
        cpu = self.make_cpu({0x00: 0xA108, 0x02: 0xC000})
        cpu.registers[1] = 0xA5
        cpu.run()
        self.assertEqual(cpu.registers[1], 0xA5)

    def test_conditional_jump_taken(self):
        cpu = self.make_cpu({
            0x00: 0xB106,
            0x02: 0xC000,
            0x06: 0xC000,
        })
        cpu.registers[1] = cpu.registers[0]
        result = cpu.run(trace=True)
        self.assertEqual(result.reason, "HALT")
        self.assertEqual(result.steps, 2)
        self.assertEqual(result.pc, 0x06)
        self.assertIn("JUMP TAKEN", "\n".join(result.trace))

    def test_conditional_jump_not_taken(self):
        cpu = self.make_cpu({0x00: 0xB106, 0x02: 0xC000, 0x06: 0xC000})
        cpu.registers[0] = 0x00
        cpu.registers[1] = 0x01
        result = cpu.run()
        self.assertEqual(result.reason, "HALT")
        self.assertEqual(result.pc, 0x02)

    def test_B0_is_unconditional_jump(self):
        cpu = self.make_cpu({0x00: 0xB008, 0x02: 0xC000, 0x08: 0xC000})
        cpu.registers[0] = 0x55
        result = cpu.run()
        self.assertEqual(result.reason, "HALT")
        self.assertEqual(result.steps, 2)
        self.assertEqual(result.pc, 0x08)

    def test_cpu_only_loop_has_21_steps_and_reports_halt_address(self):
        # R0=01 and R1=80 are initialized before execution.
        # Each pass rotates R1, checks it, and jumps back if not equal.
        cpu = self.make_cpu({
            0x00: 0xA101,  # Rotate R1 right by 1.
            0x02: 0xB108,  # If R1 == R0, jump to HALT at 08.
            0x04: 0xB000,  # Otherwise jump back to 00.
            0x08: 0xC000,  # HALT
        })
        cpu.registers[0] = 0x01
        cpu.registers[1] = 0x80
        result = cpu.run(trace=True)
        self.assertEqual(result.reason, "HALT")
        self.assertEqual(result.steps, 21)
        self.assertEqual(cpu.registers[1], 0x01)
        self.assertEqual(result.pc, 0x08)
        self.assertIn("  21 08 C000", "\n".join(result.trace))

    def test_step_limit_protects_from_infinite_loop(self):
        cpu = self.make_cpu({0x00: 0xB000})
        result = cpu.run(max_steps=5)
        self.assertEqual(result.reason, "STEP LIMIT REACHED")
        self.assertEqual(result.steps, 5)
        self.assertEqual(result.pc, 0x00)

    def test_invalid_opcode_reports_instruction_address(self):
        cpu = self.make_cpu({0x00: 0x0000})
        result = cpu.run(trace=True)
        self.assertEqual(result.reason, "INVALID INSTRUCTION at PC=00")
        self.assertEqual(result.error, "INVALID INSTRUCTION at PC=00")
        self.assertEqual(result.pc, 0x00)
        self.assertIn("INVALID INSTRUCTION at PC=00", "\n".join(result.trace))
        self.assertNotIn(": 0000", result.reason)

    def test_pc_wraps_after_fetch_at_FE_but_halt_reports_FE(self):
        memory = [0] * 256
        memory[0xFE] = 0xC0
        memory[0xFF] = 0x00
        cpu = CPU(memory)
        result = cpu.run(start=0xFE)
        self.assertEqual(result.reason, "HALT")
        self.assertEqual(result.pc, 0xFE)

    def test_instruction_at_FF_wraps_second_byte_to_00(self):
        memory = [0] * 256
        # Instruction 0xC000 begins at FF; low byte is stored at 00.
        memory[0xFF] = 0xC0
        memory[0x00] = 0x00
        cpu = CPU(memory)
        result = cpu.run(start=0xFF)
        self.assertEqual(result.reason, "HALT")
        self.assertEqual(result.pc, 0xFF)

    def test_words_to_memory_rejects_odd_instruction_address(self):
        with self.assertRaises(ValueError):
            words_to_memory({0x01: 0xC000})

    def test_words_to_memory_rejects_too_large_instruction(self):
        with self.assertRaises(ValueError):
            words_to_memory({0x00: 0x10000})


    def test_demo_trace_header_and_halt_effect(self):
        cpu = self.make_cpu({0x00: 0xC000})
        result = cpu.run(trace=True)
        self.assertEqual(
            result.trace[0],
            "STEP PC IR   INSTRUCTION             EFFECT"
        )
        self.assertEqual(result.trace[-1].rstrip(), "   1 00 C000  HALT")
        self.assertEqual(result.trace[0], "STEP PC IR   INSTRUCTION             EFFECT")

    def test_trace_column_spacing_and_extension_effect_text(self):
        def out_handler(cpu, instruction):
            return "output: 12"

        cpu = CPU(
            words_to_memory({0x00: 0xF201, 0x02: 0xC000}),
            extension_handlers={0xF: out_handler},
        )
        result = cpu.run(trace=True)
        self.assertEqual(result.trace[0], "STEP PC IR   INSTRUCTION             EFFECT")
        self.assertEqual(
            result.trace[1],
            "   1 00 F201  OUT R2 as signed        output: 12",
        )
        self.assertEqual(result.trace[2].rstrip(), "   2 02 C000  HALT")

    def test_video_confirmed_role_a_disassembly(self):
        self.assertEqual(CPU.disassemble(0x2005), "LOAD R0 <- 05")
        self.assertEqual(CPU.disassemble(0x3280), "STORE [80] <- R2")
        self.assertEqual(CPU.disassemble(0xF201), "OUT R2 as signed")
        self.assertEqual(CPU.disassemble(0xF303), "OUT R3 as float")
        self.assertEqual(CPU.disassemble(0xF300), "OUT R3 as hex")
        self.assertEqual(CPU.disassemble(0xF402), "OUT R4 as character")


if __name__ == "__main__":
    unittest.main(verbosity=2)
