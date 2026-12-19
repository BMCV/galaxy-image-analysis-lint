# Issues with input parameters, validators, or output datatypes
GIA101 = 'Use `format="tabular,tsv"` for table data input parameters or a superset thereof.'
GIA102 = 'Use `tiff` instead of `tif`.'
GIA103 = 'Use `format="tabular"` for table data output.'
GIA111 = 'Test multi-channel images unless the input has the single-channel validator.'
GIA112 = 'Test multi-frame images unless the input has the single-frame validator.'
GIA113 = 'Test 3-D images unless the input has the 2-D validator.'
GIA114 = 'Test 2-D images unless the input has the 3-D validator.'
GIA115 = 'Test non-binary images unless the input has the binary validator.'

# Issues with the `command` or `configfiles` sections
GIA201 = 'Zarr input images require special treatment within the `command` of the tool.'
GIA202 = 'Cheetah code is invalid.'
GIA203 = 'Cheetah code for `configfile` recognized as JSON but JSON code is invalid.'
GIA204 = 'Cheetah code yields not the expected result.'
GIA205 = 'Command uses Python script that is not referenced under `required_files`.'

# Issues with annotations
GIA301 = 'Image data tools should be annotated with the EDAM operation `operation_3443` by convention.'

# Issues with requirements
GIA401 = 'When using containers, provide both Docker and Singularity images.'
GIA402 = 'Container images must have an explicit tag other than `latest`.'
