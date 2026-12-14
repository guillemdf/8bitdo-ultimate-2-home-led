import ciclo_autorizado as c
from ciclo_autorizado import require, fw

PORT_HASH = None

def position(root):
    location = c.port(root)
    require(fw.digest(location.encode())==PORT_HASH,"Puerto diferente al original")
    return location
