"""Schedule replay fixtures using the assembler's native protocol importer."""
from assembler import lift_native_protocol


def schedule_native_protocol(function, reuse="off"):
    function = lift_native_protocol(function)
    if reuse != "off":
        function = function.plan_reuse(add=reuse == "planned").function
    scheduled = function.schedule()
    scheduled.verify_schedule()
    return scheduled
