"""DTOs shared by every kind of component - the composite's uniform view.

The kind-specific variants (tool.py, workflow.py) extend the base classes here; the unions
an endpoint returns when it serves both kinds live in component_variants.py.
"""

import uuid
from datetime import datetime

from pydantic import Field, field_validator

from app.api.dto.base import CamelModel
from app.api.link.model import LinkModel
from app.application.commands.commands import ComponentCommandType
from app.domain.compatibility.format_label import FormatLabelSource
from app.domain.compatibility.port_check import ConnectionStatus
from app.domain.models.component import (
    MAX_DEPRECATION_NOTE_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    ComponentKind,
    ComponentSource,
    ComponentStatus,
)
from app.domain.models.component_domain import VALID_DOMAINS
from app.domain.models.parameter import ParameterDirection


def _validate_domain_list(value: list[str]) -> list[str]:
    if not value:
        raise ValueError("at least one domain is required")
    invalid = [d for d in value if d not in VALID_DOMAINS]
    if invalid:
        raise ValueError(f"domains must each be one of {VALID_DOMAINS}, got invalid: {invalid}")
    seen: set[str] = set()
    return [d for d in value if not (d in seen or seen.add(d))]


class DomainsValidatorMixin:
    """Shared by DTOs where `domains` is required."""

    @field_validator("domains")
    @classmethod
    def validate_domains(cls, value: list[str]) -> list[str]:
        return _validate_domain_list(value)


class OptionalDomainsValidatorMixin:
    """Shared by DTOs where `domains` may be left out - a new version keeps its lineage's,
    the command DTO uses them for UPDATE_DOMAIN only."""

    @field_validator("domains")
    @classmethod
    def validate_domains(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _validate_domain_list(value)


class EmptyDescriptionToNoneMixin:
    # a blank Swagger/form field arrives as "", not omitted - an empty description must
    # fall back to the CWL's own `doc:` field (see ToolsService.create_manual /
    # add_manual_version, which only auto-extract when description is None), not get
    # stored as "" verbatim
    @field_validator("description", mode="before")
    @classmethod
    def empty_description_to_none(cls, value: str | None) -> str | None:
        return None if value == "" else value


MAX_FORMAT_LABEL_LENGTH = 64


class FormatLabelDto(CamelModel):
    """A hand-written label for a File port without an ontology format, e.g. "RDS"."""

    name: str
    direction: ParameterDirection
    #: null or blank clears the label
    label: str | None = Field(default=None, max_length=MAX_FORMAT_LABEL_LENGTH)


class ParameterDto(CamelModel):
    """One port of a component - a tool's input/output, or a workflow's own."""

    id: uuid.UUID
    name: str
    cwl_type: str
    default_value: str | None
    description: str | None
    format: str | None
    format_label: str | None
    # the owning component's ontology (Component.ontology_url), repeated per port so the
    # builder can tell from a port alone whether two formats are comparable
    ontology_url: str | None
    #: where format_label came from - null when there is neither label nor ontology format
    format_label_source: FormatLabelSource | None
    #: whether a hand-written label may be set on this port (UPDATE_FORMAT_LABELS, upload)
    accepts_manual_format_label: bool
    direction: ParameterDirection


class PreviewParameterDto(CamelModel):
    """A previewed port. Deliberately NOT ParameterDto: that carries a real uuid primary
    key, and these are never persisted - the id here is a synthetic, stable-within-one-
    response string that only exists to give the UI a list key."""

    id: str
    name: str
    cwl_type: str
    default_value: str | None
    description: str | None
    format: str | None
    format_label: str | None
    ontology_url: str | None
    format_label_source: FormatLabelSource | None
    accepts_manual_format_label: bool
    direction: ParameterDirection


class ComponentCreatorDto(CamelModel):
    id: uuid.UUID
    email: str
    first_name: str | None
    last_name: str | None


class ComponentMatchDto(CamelModel):
    """A palette candidate's best fit on the canvas."""

    #: higher ranks first; negative when the component has no data inputs at all
    score: int
    #: compatible (format-checked) or unverified (the types fit, the formats are unknown)
    status: ConnectionStatus | None
    #: the canvas component whose outputs it fits - null when nothing matched
    component_id: uuid.UUID | None
    component_name: str | None


class ComponentListItemBaseDto(CamelModel, LinkModel):
    """What every list row carries, whatever the kind - see ToolListItemDto / WorkflowListItemDto."""

    kind: ComponentKind
    id: uuid.UUID
    name: str
    description: str | None
    author_name: str | None
    created_by: ComponentCreatorDto | None
    version: int
    domains: list[str]
    status: ComponentStatus
    deprecation_note: str | None = None
    first_published_at: datetime | None = None
    created_at: datetime
    is_favorite: bool
    version_count: int | None = None
    # opt-in only (`?includeParameters=true`), hence None rather than []: browse/home/mine
    # never read it and shouldn't pay for it, while the workflow builder needs the ports of
    # every listed component at once to rank its palette. Costs no extra query - the
    # relationship is already lazy="selectin", so these rows are loaded either way.
    parameters: list[ParameterDto] | None = None
    # only present when the request passed `rankAgainst` - how this component fits the
    # builder canvas it was ranked against (null: nothing on the canvas fits it)
    match: ComponentMatchDto | None = None


class SupersedingVersionDto(CamelModel):
    """The newer published version that keeps an older one from being published."""

    id: uuid.UUID
    version: int


class ComponentDetailBaseDto(CamelModel, LinkModel):
    """What every detail view carries, whatever the kind - see ToolDetailDto / WorkflowDetailDto."""

    kind: ComponentKind
    id: uuid.UUID
    name: str
    author_name: str | None
    created_by: ComponentCreatorDto | None
    description: str | None
    repo_url: str | None
    repo_commit_sha: str | None
    doi: str | None
    version: int
    cwl_content: str
    ontology_url: str | None
    domains: list[str]
    source: ComponentSource
    status: ComponentStatus
    #: why the version is deprecated - set only while it is
    deprecation_note: str | None = None
    first_published_at: datetime | None = None
    #: until when the published version may still be unpublished (and then deleted) - None
    #: once its window has closed, or while it isn't published
    unpublishable_until: datetime | None = None
    #: the newest published version above this one - while set, this version can't be
    #: published or undeprecated
    superseded_by: SupersedingVersionDto | None = None
    #: the component's ports - a workflow's are its own inputs/outputs
    parameters: list[ParameterDto]
    created_at: datetime
    updated_at: datetime
    is_favorite: bool


class ComponentUsageDto(CamelModel):
    """A workflow version running some version(s) of a component - "Used in these workflows"."""

    id: uuid.UUID
    name: str
    version: int
    #: draft only ever shows up for the viewer's own workflows
    status: ComponentStatus
    #: which versions of the component its steps use, ascending
    component_versions: list[int]


class ComponentImpactDraftDto(CamelModel):
    id: uuid.UUID
    name: str


class ComponentAncestorDto(CamelModel):
    """A public workflow running the component at some depth. Named after no status on
    purpose - any public status may show up here, so `status` says which."""

    id: uuid.UUID
    name: str
    version: int
    status: ComponentStatus
    created_by: ComponentCreatorDto | None
    #: own published workflows only: still within its unpublish window, so it can become a
    #: draft along with the version - false blocks the unpublish
    unpublishable: bool = False


class SupersededVersionDto(CamelModel):
    """An older published version that publishing would deprecate."""

    id: uuid.UUID
    kind: ComponentKind
    name: str
    version: int
    #: the version that replaces it - the note it gets reads "Superseded by v<this>"
    superseded_by_version: int
    #: workflows whose steps run exactly this version - they keep working
    workflow_count: int


class PublishImpactDto(CamelModel):
    """What publishing this version would deprecate - read by the publish dialog beforehand.
    Includes the older versions of draft components a workflow publishes along with it."""

    supersedes: list[SupersededVersionDto]
    #: how long after publishing it may still be unpublished - after that only deprecated
    unpublish_window_seconds: int


class ComponentImpactDto(CamelModel):
    """What unpublishing or deleting this exact version touches - read by both dialogs
    before the action. Other users' private workflows and drafts are only counted, never
    named; public workflows are visible to everyone, so they are named with their owner."""

    #: the caller's public workflows running it at any depth - they become drafts with it
    own_public_ancestors: list[ComponentAncestorDto]
    #: other users' public workflows running it at any depth - non-empty means it is blocked
    foreign_public_ancestors: list[ComponentAncestorDto]
    #: the workflows whose steps use exactly this version - what a delete unmatches
    workflows: list[ComponentUsageDto]
    hidden_workflow_count: int
    drafts: list[ComponentImpactDraftDto]
    other_draft_count: int


class ExistingComponentDto(CamelModel):
    """The component currently holding a name, returned when that name is taken."""

    id: uuid.UUID
    kind: ComponentKind
    name: str
    version: int
    domains: list[str]
    status: ComponentStatus
    created_at: datetime
    #: its owner - the one to contact when can_add_version is false
    created_by: ComponentCreatorDto | None
    can_add_version: bool


class NameAvailabilityDto(CamelModel):
    """Whether a name can still be claimed for a new lineage - of either kind, since names
    are one key across tools and workflows. Lets a caller warn (and offer to reuse the
    existing component) while the user is typing, instead of only failing with a 409
    after the whole upload has been submitted."""

    name: str
    available: bool
    #: the latest version of the lineage already holding this name, if any
    existing: ExistingComponentDto | None


class ComponentCommandExecuteRequestDto(OptionalDomainsValidatorMixin, EmptyDescriptionToNoneMixin, CamelModel):
    command: ComponentCommandType = Field(..., description="The specific action to perform on the component")
    note: str | None = Field(default=None, description="Optional note for the command execution")
    description: str | None = Field(
        default=None,
        max_length=MAX_DESCRIPTION_LENGTH,
        description="New description; only used by the UPDATE_DESCRIPTION command",
    )
    domains: list[str] | None = Field(
        default=None,
        json_schema_extra={"items": {"enum": VALID_DOMAINS}},
        description="New domains; only used by the UPDATE_DOMAIN command",
    )
    publish_components: bool = Field(
        default=False,
        description="PUBLISH of a workflow only: also publish the draft components it runs, at any depth",
    )
    unpublish_parents: bool = Field(
        default=False,
        description="UNPUBLISH only: also unpublish your own public workflows that run this version, at any depth",
    )
    deprecation_note: str | None = Field(
        default=None,
        max_length=MAX_DEPRECATION_NOTE_LENGTH,
        description="DEPRECATE only: why the version is deprecated, shown to everyone who sees or runs it",
    )
