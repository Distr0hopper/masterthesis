import uuid


class ComponentNotFoundError(Exception):
    def __init__(self, component_id: uuid.UUID, kind: str = "Component") -> None:
        # kind names what the caller asked for - /tools/{id} with a workflow's id is a
        # "Tool ... not found", even though a component with that id exists
        super().__init__(f"{kind} {component_id} not found")


class CwlNotValidError(Exception):
    """cwltool --validate rejected CWL as it arrived - the repository stores none it does
    not accept, so every export is made of valid documents."""

    def __init__(self, context: str, report: str) -> None:
        super().__init__(f"{context} CWL is not valid (cwltool --validate):\n{report}")


class InvalidCwlError(Exception):
    def __init__(self, context: str, reason: str) -> None:
        super().__init__(f"{context} CWL could not be parsed: {reason}")


class PackagingFailedError(Exception):
    def __init__(self, repo_name: str, reason: str) -> None:
        super().__init__(f"Packaging '{repo_name}' failed: {reason}")


class PackagedCommitChangedError(Exception):
    def __init__(self, repo_name: str, expected_commit_sha: str, commit_sha: str | None) -> None:
        super().__init__(
            f"'{repo_name}' changed since it was reviewed (commit {expected_commit_sha[:7]} is now "
            f"{(commit_sha or 'unknown')[:7]}) - please review it again"
        )


class PackagingServiceUnavailableError(Exception):
    def __init__(self) -> None:
        super().__init__("The packaging service is currently unavailable, please try again later")


class AlreadyPackagedError(Exception):
    def __init__(self, repo_name: str, commit_sha: str) -> None:
        super().__init__(f"Component '{repo_name}' at commit {commit_sha} is already packaged")


class ManualUploadCannotBeRepackagedError(Exception):
    def __init__(self) -> None:
        super().__init__("Cannot repackage a manually uploaded component")


class SupersededVersionError(Exception):
    """A newer version of the lineage is published - an older one can't be published next to it."""

    def __init__(self, name: str, version: int, newer_version: int) -> None:
        super().__init__(
            f"'{name}' v{newer_version} is published, so v{version} is superseded - unpublish or delete "
            f"v{newer_version} first"
        )


class PackagedToolCannotTakeUploadError(Exception):
    """A packaged lineage's versions come from its repo - an uploaded CWL would break that."""

    def __init__(self, name: str) -> None:
        super().__init__(f"'{name}' is packaged from GitHub - repackage it instead of uploading a new version")


class ComponentNameAlreadyExistsError(Exception):
    """Names are the lineage key, unique across tools and workflows alike."""

    def __init__(self, name: str, hint: str = "add a new version instead of creating a new component") -> None:
        self.name = name
        super().__init__(f"A component named '{name}' already exists - {hint}")


class ComponentKindMismatchError(Exception):
    """A new version must keep its lineage's kind - a lineage never mixes tools and workflows."""

    def __init__(self, name: str, kind: str) -> None:
        super().__init__(f"'{name}' is a {kind} - a new version of it must be a {kind} too")


class MissingCommandPayloadError(Exception):
    """A command was sent without the payload field it needs (e.g. UPDATE_DOMAIN with no domain).

    The request DTO can't enforce this: one model serves every component command, so each
    payload field has to stay optional there and the per-command requirement lands here.
    """

    def __init__(self, command: str, field: str) -> None:
        super().__init__(f"Command {command} requires a '{field}'")


class ComponentUsedByOthersError(Exception):
    """Unpublishing or deleting this version would break public workflows of other users -
    they run it, and only their owners may take them out of public view."""

    def __init__(self, workflows: list[str]) -> None:
        self.workflows = workflows
        super().__init__(
            f"Used by public workflow(s) of other users: {', '.join(workflows)} - contact their owners "
            "or publish a fixed version instead"
        )


class ComponentHasPublicParentsError(Exception):
    """Unpublishing or deleting this version takes the caller's own public workflows that run
    it out of public view too - which they have to opt into."""

    def __init__(self, workflows: list[str]) -> None:
        self.workflows = workflows
        super().__init__(
            f"Used by your public workflow(s) {', '.join(workflows)} - confirm that they become drafts as well"
        )


class ComponentsWithoutDomainsError(Exception):
    """A version going public needs at least one domain - it is how others find it."""

    def __init__(self, labels: list[str]) -> None:
        self.labels = labels
        super().__init__(f"Set at least one domain before publishing: {', '.join(labels)}")


class UnpublishWindowClosedError(Exception):
    """The version went public too long ago to become a draft again - others may already run,
    nest or cite it. It can only be deprecated now."""

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} was published too long ago to be unpublished - deprecate it instead")


class OnlyDraftsCanBeDeletedError(Exception):
    """A version that is public (or was, past its unpublish window) is never deleted - others
    may reference it. Deprecating it retracts it without breaking anyone."""

    def __init__(self, label: str) -> None:
        super().__init__(f"{label} is public - only drafts can be deleted, deprecate it instead")


class ComponentHasLockedParentsError(Exception):
    """The caller's own published workflows running this version are past their unpublish
    window - they can't become drafts anymore, so they block the cascade."""

    def __init__(self, workflows: list[str]) -> None:
        self.workflows = workflows
        super().__init__(
            f"Used by your workflow(s) {', '.join(workflows)}, published too long ago to be unpublished "
            "- deprecate this version instead"
        )


class ComponentHasDeprecatedParentsError(Exception):
    """The caller's own public workflows running this version include deprecated ones - a
    deprecated version never goes straight back to draft, so they block the cascade."""

    def __init__(self, workflows: list[str]) -> None:
        self.workflows = workflows
        super().__init__(
            f"Used by your deprecated workflow(s) {', '.join(workflows)} - undeprecate them first, "
            "or deprecate this version instead"
        )


class ComponentDeprecatedError(Exception):
    """A deprecated version keeps working where it already runs, but takes no new dependents."""

    def __init__(self, label: str, note: str | None) -> None:
        super().__init__(f"{label} is deprecated{f' ({note})' if note else ''} - pick a newer version instead")
