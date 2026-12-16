# VOLE Machine Simulator — Role B (CPU Core)

Role B implements the CPU core for the VOLE machine simulator.

## Scope

- 16 general-purpose 8-bit registers (`R0`–`RF`)
- 256-byte memory interface
- 8-bit program counter (`PC`) and 16-bit instruction register (`IR`)
- instruction fetch, decode and execution
- trace output with whitespace-aligned `STEP`, `PC`, `IR`, `INSTRUCTION` (23-character field) and `EFFECT` columns
- MOVE, ADD, OR, AND, XOR, ROTATE, conditional JUMP and HALT
- invalid-instruction handling and a configurable step limit

Role A is responsible for program loading, memory operations and its assigned
instructions. Role C is responsible for floating-point support. The full
simulator must be integrated with those modules before programs using their
instructions can be run end-to-end.

## Repository layout

```text
vole_cpu_B/
├── cpu.py
├── README.md
├── .gitignore
└── tests/
    ├── test_cpu.py
    ├── programs/
    └── expected/
```

## Run the tests

Python 3.10 or newer is recommended. No third-party packages are required.

From this directory:

```bash
python -m unittest discover -s tests -v
```

## Trace format

When `trace=True`, `CPU.run()` returns a trace whose first line is the column
header:

```text
STEP PC IR   INSTRUCTION           EFFECT
   1 00 2005  LOAD R0 <- 05           R0=05
   2 02 2107  LOAD R1 <- 07           R1=07
   3 04 5201  ADD R2 <- R0 + R1       R2=0C
   4 06 3280  STORE [80] <- R2        [80]=0C
   5 08 F201  OUT R2 as signed        output: 12
   6 0A C000  HALT
```

The LOAD, STORE and OUT lines above document the display format visible in
the supplied demonstration. Their execution is **not implemented by Role B**:
the corresponding extension handlers must be provided by the integrating
modules. The HALT row intentionally has an empty EFFECT column.

## Integration interface

Other roles can provide instructions through `extension_handlers`, a mapping
from opcode nibble to a callable with this signature:

```python
def handler(cpu, instruction):
    # Update CPU registers, memory, outputs, etc.
    # Return the EFFECT text for the trace row.
    return "output: 12"  # Example for an OUT handler
```

Example:

```python
cpu = CPU(memory, extension_handlers={0x2: load_handler})
result = cpu.run(trace=True)
```

The handlers own the semantics and EFFECT text of their instructions. For the
video-confirmed OUT example, the handler should return `output: 12`; for STORE,
it should return the changed-memory text such as `[80]=0C`. The CPU disassembler
only supplies the display descriptions for opcodes 2, 3 and F.

## CPU behavior and conventions

- Instructions are fetched as two consecutive bytes.
- The PC advances by two bytes after a normal fetch and wraps in the 256-byte
  address space.
- HALT and invalid instructions count as executed steps. The reported PC is
  the address of the instruction that stopped execution.
- A step-limit stop reports the PC of the next instruction to be fetched.
- ADD stores the low 8 bits. Signed overflow is reported in the EFFECT text
  and does not stop execution.
- `B0XY` is unconditional because `R0 == R0`.
- `words_to_memory()` converts 16-bit instruction words at even byte addresses
  into the shared 256-byte memory representation.

## Known integration boundary

This repository is the Role B component, not the complete team simulator.
In particular, it cannot independently reproduce the full demonstration
program containing LOAD, STORE and OUT until the other roles' handlers,
loader, output formatting and final-state reporter are connected.
The display wording for MOVE, OR, AND, XOR, ROTATE, JUMP, overflow, invalid
instructions and step-limit reporting should be confirmed against the
instructor's reference where the demonstration does not show those cases.
