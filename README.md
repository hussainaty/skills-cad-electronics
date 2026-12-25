# CAD and Inventor for circuits and electronics

Area 4 of 10 under [ai-agent-skills](https://github.com/hussainaty/ai-agent-skills), which installs every area together.

## Skills

- [`circuit-rules`](skills/circuit-rules): electrical rule check of a KiCad or JSON netlist: LED current, shorts, resistor power, capacitor voltage, decoupling

Every script is read-only and tested; `SKILL.md` says what was measured and what was not.

## Check

```
python tools/validate_skills.py skills
python tools/skill_pack.py verify
```
