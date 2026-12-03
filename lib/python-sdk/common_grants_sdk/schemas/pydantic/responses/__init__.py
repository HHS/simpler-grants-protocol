"""Response schemas for the CommonGrants API."""

from .award import (
    AwardResponse,
    AwardsFilteredResponse,
    AwardsListResponse,
    AwardsSortedResponse,
)
from .base import DefaultResponse
from .error import Error
from .opportunity import (
    OpportunitiesListResponse,
    OpportunitiesSearchResponse,
    OpportunityResponse,
)
from .version_errors import (
    VersionConflictDetail,
    VersionErrorDetail,
    VersionErrorDetailBase,
    VersionErrorScope,
    VersionMalformedDetail,
    VersionRetiredDetail,
    VersionUnsupportedDetail,
)
from .success import (
    Filtered,
    FilterInfo,
    Paginated,
    Sorted,
    Success,
)

__all__ = [
    "AwardResponse",
    "AwardsFilteredResponse",
    "AwardsListResponse",
    "AwardsSortedResponse",
    "DefaultResponse",
    "Error",
    "Filtered",
    "FilterInfo",
    "OpportunitiesListResponse",
    "OpportunitiesSearchResponse",
    "OpportunityResponse",
    "Paginated",
    "Sorted",
    "Success",
    "VersionConflictDetail",
    "VersionErrorDetail",
    "VersionErrorDetailBase",
    "VersionErrorScope",
    "VersionMalformedDetail",
    "VersionRetiredDetail",
    "VersionUnsupportedDetail",
]
