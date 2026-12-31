# Digital Film releases

Include a new application version in every feature update. For a set of features shipped together, bump the minor version once and reset the patch version. Use the next patch version for fixes. The single source of truth is `packaging/version.nsh`. Update the installer links and feature notes in README.md in the same change.

Run `python -m unittest discover -v` and `python desktop.py --self-test` before publishing. For renderer changes check a detail crop against the corresponding full render and compare Auto and Full exports. Keep camera files and personal test outputs out of the repository.

The existing Windows installer workflow publishes after a version change on main. When publishing, check its Windows tests, versioned setup and checksum. Report a pending or failed build accurately.
