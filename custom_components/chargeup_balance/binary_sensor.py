"""Problem: på när elmätaren eller laddaren inte svarar (för den röda rutan i kortet)."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import ChargeUpEntity


class ProblemSensor(ChargeUpEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, controller) -> None:
        super().__init__(controller, "binary_sensor", "problem")

    @property
    def is_on(self) -> bool:
        return bool(self.controller.alarms)

    @property
    def extra_state_attributes(self):
        return {"meter_offline": "meter" in self.controller.alarms,
                "charger_offline": "charger" in self.controller.alarms}


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ProblemSensor(entry.runtime_data)])
