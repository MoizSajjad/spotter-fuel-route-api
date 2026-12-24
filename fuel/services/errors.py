class PlanError(Exception):
    """A problem the API caller should see. `status` is the HTTP status to return."""

    status = 400


class LocationNotFound(PlanError):
    pass


class NoFeasiblePlan(PlanError):
    status = 422


class UpstreamError(PlanError):
    status = 502
