"""An LLM that answers at random, on every off-script message in every state: nothing may be booked."""
import random, sys, itertools
import os; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import eval.offscript as O
from app.agent import engine
from app.agent.parser import Parsed
from app.agent.llm import ALLOWED
random.seed(3)
def chaos(text, lang):
    i = random.choice(sorted(ALLOWED))
    return Parsed(i, day_offset=random.choice([None,0,1,2]), slot=random.choice([None,"morning","evening"]))
writes = n = 0
for (name,(reason,setup)), text in itertools.product(O.STATES.items(), O.POOL):
    st, nd, ctx = O.drive(reason, setup)
    ctx.llm_read = chaos
    for _ in range(3):
        r = engine.on_message(st, text, nd, ctx); n += 1
        if r.write and r.write.get("action") != "opt_out":
            writes += 1; print("WRITE", name, repr(text), r.write); break
        st = r.state
print(n, "chaos-LLM turns,", writes, "writes")
