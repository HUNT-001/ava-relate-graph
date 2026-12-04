"""RV32IM mnemonics: the reference set and a small decoder.

The decoder covers RV32I + M (plus the SYSTEM/FENCE forms AVA logs carry).
It is used only when a commit-log record has no `disasm`; when `disasm` is
present its first token wins, because that is what the simulator reported.
"""
from __future__ import annotations

from typing import Optional

RV32I = (
    "lui auipc jal jalr beq bne blt bge bltu bgeu lb lh lw lbu lhu sb sh sw "
    "addi slti sltiu xori ori andi slli srli srai add sub sll slt sltu xor srl "
    "sra or and fence ecall ebreak"
).split()
RV32M = "mul mulh mulhsu mulhu div divu rem remu".split()
ZICSR = "csrrw csrrs csrrc csrrwi csrrsi csrrci".split()
PRIV = "mret wfi".split()

RV32IM = tuple(RV32I + RV32M)
REFERENCE = {"rv32i": tuple(RV32I), "rv32im": RV32IM, "rv32im_zicsr": RV32IM + tuple(ZICSR + PRIV)}

# Assembler aliases that name a base instruction.
ALIASES = {"nop": "addi", "mv": "addi", "li": "addi", "not": "xori", "neg": "sub",
           "seqz": "sltiu", "snez": "sltu", "j": "jal", "jr": "jalr", "ret": "jalr",
           "beqz": "beq", "bnez": "bne", "blez": "bge", "bgez": "bge", "bltz": "blt",
           "bgtz": "blt", "csrr": "csrrs", "csrw": "csrrw", "csrs": "csrrs", "csrc": "csrrc"}

_BRANCH = {0: "beq", 1: "bne", 4: "blt", 5: "bge", 6: "bltu", 7: "bgeu"}
_LOAD = {0: "lb", 1: "lh", 2: "lw", 4: "lbu", 5: "lhu"}
_STORE = {0: "sb", 1: "sh", 2: "sw"}
_OPIMM = {0: "addi", 2: "slti", 3: "sltiu", 4: "xori", 6: "ori", 7: "andi"}
_OP = {(0, 0): "add", (0, 0x20): "sub", (1, 0): "sll", (2, 0): "slt", (3, 0): "sltu",
       (4, 0): "xor", (5, 0): "srl", (5, 0x20): "sra", (6, 0): "or", (7, 0): "and"}
_MULDIV = ("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu")
_CSR = {1: "csrrw", 2: "csrrs", 3: "csrrc", 5: "csrrwi", 6: "csrrsi", 7: "csrrci"}


def decode(word: int) -> Optional[str]:
    """Mnemonic of a 32-bit RV32IM instruction, or None if not recognised."""
    op, f3, f7 = word & 0x7F, (word >> 12) & 7, word >> 25
    if op == 0x37:
        return "lui"
    if op == 0x17:
        return "auipc"
    if op == 0x6F:
        return "jal"
    if op == 0x67 and f3 == 0:
        return "jalr"
    if op == 0x63:
        return _BRANCH.get(f3)
    if op == 0x03:
        return _LOAD.get(f3)
    if op == 0x23:
        return _STORE.get(f3)
    if op == 0x13:
        if f3 == 1 and f7 == 0:
            return "slli"
        if f3 == 5:
            return {0: "srli", 0x20: "srai"}.get(f7)
        return _OPIMM.get(f3)
    if op == 0x33:
        return _MULDIV[f3] if f7 == 1 else _OP.get((f3, f7))
    if op == 0x0F:
        return "fence"
    if op == 0x73:
        if f3 == 0:
            return {0x00000073: "ecall", 0x00100073: "ebreak",
                    0x30200073: "mret", 0x10500073: "wfi"}.get(word)
        return _CSR.get(f3)
    return None


def mnemonic(record: dict) -> str:
    """Best mnemonic for a commit-log record or mismatch entry."""
    dis = (record or {}).get("disasm")
    if dis:
        tok = str(dis).split()[0].lower()
        return ALIASES.get(tok, tok)
    raw = (record or {}).get("instr")
    if raw is not None:
        try:
            word = int(raw, 16) if isinstance(raw, str) else int(raw)
        except ValueError:
            return "unknown"
        return decode(word) or "unknown"
    return "unknown"
