class VehicleAlreadyExists(Exception):
    pass


class VehicleNotFound(Exception):
    pass


class AlertNotFound(Exception):
    pass


class AlertNotOwned(Exception):
    pass


class AlertNotPending(Exception):
    pass


class PlanNotFound(Exception):
    pass


class PriceChanged(Exception):
    pass


class PlanInactive(Exception):
    pass


class PlanAlreadyExists(Exception):
    pass


class PlanInUse(Exception):
    pass


class SubscriptionNotFound(Exception):
    pass


class SubscriptionNotPayable(Exception):
    pass


class ProfileAlreadyExists(Exception):
    pass


class ProfileIncomplete(Exception):
    pass


class EmailAlreadyInUse(Exception):
    pass
