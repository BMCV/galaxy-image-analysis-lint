# Lint codes

## Input parameters, validators, and output datatypes

- **GIA101:** Use `format="tabular,tsv"` for table data input parameters or a superset thereof.
- **GIA102:** Use `tiff` instead of `tif`.
- **GIA103:** Use `format="tabular"` for table data output.
- **GIA110:** Test multi-channel images unless the input has the single-channel validator.
- **GIA111:** Test multi-frame images unless the input has the single-frame validator.
- **GIA112:** Test 3-D images unless the input has the 2-D validator.
- **GIA113:** Test 2-D images unless the input has the 3-D validator.
- **GIA114:** Test non-binary images unless the input has the binary validator.

GIA110–GIA114 check each image input for test coverage unless its corresponding
validator is present. Tests must reference local files in the tool's `test-data`
directory. Images and their axes are read using giatools, including its
OME-Zarr backend. Unknown axes, unsupported formats, and unreadable files cannot
establish coverage; inspection failures are included in the diagnostic. Tests
expecting failure do not count as coverage.

## Command and configfiles sections

- **GIA201:** Zarr input images require special treatment within the `command` of the tool.
- **GIA202:** Cheetah code is invalid.
- **GIA203:** Cheetah code for `configfile` recognized as JSON but JSON code is invalid.
- **GIA204:** Cheetah code yields not the expected result.
- **GIA205:** Command uses Python script that is not referenced under `required_files`.

## Annotations

- **GIA301:** Image data tools should be annotated with the EDAM operation `operation_3443` by convention.

## Requirements

- **GIA401:** When using containers, provide both Docker and Singularity images.
- **GIA402:** Container images must have an explicit tag other than `latest`.
