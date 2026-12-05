# sm120 v2 coverage

Baseline: `1b4c847176ae32366f186cf7d5774becf9799d3a`

- Expected source classes: **1414**
- Generated variant records: **1414**
- Missing: **0**
- Unexpected: **0**
- Duplicate source classes: **0**
- Equal mnemonic+opcode alias groups retained as distinct classes: **314**
- Exact structural alias-candidate groups retained unmerged: **38**
- Same-syntax/different-encoding selection candidates: **90**

## Capability states

| Capability | known | requires_input | unknown |
|---|---:|---:|---:|
| match | 1414 | 0 | 0 |
| encode | 1414 | 0 | 0 |
| effects | 1385 | 29 | 0 |
| flow | 1390 | 24 | 0 |
| schedule | 1414 | 0 | 0 |
| metadata | 1405 | 9 | 0 |

## Author-family coverage

| File | Families | Selected classes | Specific variants |
|---|---:|---:|---:|
| control.json | 9 | 58 | 0 |
| memory.json | 6 | 203 | 0 |
| special_writeback.json | 4 | 31 | 0 |

Every non-known row is itemized with variant, mnemonic, capability, needs and reason in `scope.json#/gaps`.

Alias candidates are evidence leads, not merge decisions.  Equal mnemonic or opcode
alone never merges a class; every source class remains independently addressable.

## Schema limitations

None.
