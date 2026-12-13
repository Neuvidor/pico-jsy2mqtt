import sys
from unittest.mock import Mock, patch
sys.path.insert(0, "source")
from config import PULSE_INPUTS
from pulses import build_inputs, LIMIT

hw = [Mock() for _ in range(4)]
pcnt = Mock(side_effect=hw, IRQ_MAX=16, INCREMENT=1, IGNORE=0)
pin = Mock(side_effect=lambda gpio, *_: gpio)
rows = list(PULSE_INPUTS)
rows[0] = (25, "rising", 80, "0.25", "L")
with patch.dict(sys.modules, {"machine": Mock(Pin=pin), "esp32": Mock(PCNT=pcnt)}):
    inputs = build_inputs(rows, (16, 17))
    for invalid in [rows[:3], rows[:3] + [rows[0]]]:
        try:
            build_inputs(invalid, ())
        except ValueError:
            continue
        raise AssertionError("configuration invalide acceptée")

data = {}
for i, obj in enumerate(inputs):
    args = pcnt.call_args_list[i]
    assert args.args == (i,) and args.kwargs["pin"] == rows[i][0]
    assert args.kwargs["rising"] == int(i == 0)
    assert args.kwargs["falling"] == int(i != 0)
    hw[i].start.assert_called_once()
    hw[i].value.return_value = i + 1
    obj.snapshot(data)
    assert data["pulse/%d/count" % (i+1)] == i+1
assert data["pulse/1/total"] == "0.25"
assert data["pulse/4/total"] == "4"

def wrap():
    inputs[0]._wrap(hw[0])
    return 2
inputs[0].irq.flags.side_effect = [16, 0]
hw[0].value.side_effect = wrap
inputs[0].snapshot(data)
assert data["pulse/1/count"] == LIMIT + 2
assert data["pulse/1/total"] == "8192.25"
print("OK - quatre PCNT, fronts, poids décimal, débordement pendant lecture")
