"""MDQ: extended Markdown processor. Logic lives in the Rust core."""
from mdq._native import (AmbiguousReferenceError, CalcError, DuplicateIdError, ImportCycleError, InvalidSyntaxError,
                         MdqError, MetadataError, MissingImportError, ReferenceFailure, ResourceLimitError,
                         SecurityDeniedError, SourceError, SourceFetchFailedError, SourceInvalidError, SourceTypeError,
                         SourceUnresolvedError, UndefinedVariableError, UnresolvedReferenceError,
                         UnsupportedFeatureError, version_info)
from mdq._api import (CalcBlock, CalcValue, Condition, DeclaredValue, DirectoryFS, Evaluation, MemoryFS, Observation,
                      PackageFS, Result, SourceDeclaration, SourcePolicy, SourceRequest, Unit, UnitCatalogue, compile, evaluate,
                      source_policy, test_source, unit_catalogue, validate_sources, encrypt, decrypt, recipient_of,
                      Block, outline, UnresolvedLink, BibEntry, bibliography, read_metadata, set_metadata,
                      remove_metadata, rename_metadata, VariableUse, variable_uses)

__version__: str = version_info()["package"]
__all__ = ["MdqError", "version_info", "__version__", "compile", "evaluate", "MemoryFS", "DirectoryFS",
           "Result", "Evaluation", "Condition", "UnresolvedLink", "CalcBlock", "CalcValue", "DeclaredValue", "Observation", "Unit",
           "UnitCatalogue", "unit_catalogue",
           "PackageFS", "SourceDeclaration", "validate_sources", "test_source",
           "SourcePolicy", "SourceRequest", "source_policy", "encrypt", "decrypt", "recipient_of", "Block", "outline",
           "BibEntry", "bibliography", "read_metadata", "set_metadata", "remove_metadata", "rename_metadata",
           "VariableUse", "variable_uses",
           "ReferenceFailure", "SourceError", "UndefinedVariableError", "MetadataError", "InvalidSyntaxError",
           "UnsupportedFeatureError", "SecurityDeniedError", "CalcError", "ResourceLimitError", "MissingImportError",
           "ImportCycleError", "AmbiguousReferenceError", "UnresolvedReferenceError", "DuplicateIdError",
           "SourceUnresolvedError", "SourceInvalidError", "SourceFetchFailedError", "SourceTypeError"]
