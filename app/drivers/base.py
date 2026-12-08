from abc import ABC, abstractmethod

class BaseONUDriver(ABC):
    @abstractmethod
    def set_vlan(self, device_id: str, vlan_id: int, port: int = 1, tagged: bool = False) -> bool:
        pass
