# Prepare the source code for a release

Use this checklist before each prerelease handoff and again on the final tag. It covers the Weft app alone. If you ship Bench, a virtual machine, a container or other vendor assets, review their permissions, source and notices separately before delivery.

## Build and check the archive

Start with a clean checkout of the exact commit or tag. Use Python 3.12, the resolved runtime dependencies, `packaging` and `flit_core`. Choose a fresh output directory.

```sh
python -m unittest discover -s tests -p test_delivery.py
python tools/check_delivery.py .local/handoff-01
```

The tool compares the app files and license in the offline wheel and source archive. It records the revision, file hashes and licenses for Desk scripts, the Weft payment page and Weft artwork. The payment page and brand files are pinned by digest in `tools/check_delivery.py`. Review changes before updating the pins. Investigate new asset types or missing notices before continuing.

## Before sending the build

1. Match the revision and each SHA-256 digest in the manifest to the delivery files. Check `source.zip` for the app, metadata, version, license, build instructions and Desk assets. Exclude credentials, private data and local plans.
2. Extract the source in an empty directory. Run `python -m pip wheel --no-deps .`. Check for the app, JSON, JavaScript and license. Reproduce the build with the actual dependencies and run [both smoke tests](testing.md).
3. Review licenses, upstream notices including Daraja’s NOTICE, local changes and any new fonts, artwork or copied code. Resolve missing provenance, AGPLv3 compatibility and source obligations before distribution. The tool cannot provide legal clearance.
4. Record the reviewer, revision, recipient build ID, date, build tools, versions, results and resolved questions outside Git. Include matching source, instructions, license, manifest and reviewed notices. Publish the reviewed v1 tag and source before production deployment.

## Hosting a modified version

If you modify Weft and users interact with that version remotely, [AGPLv3 section 13](../../LICENSE) requires a prominent offer of free access to its corresponding source. For example, put a **Source code** link on both the customer payment page and the staff interface. Test access as each user. Supply the exact deployed changes and required build and installation scripts. Keep site secrets and customer records out of the archive.

ERPNext v15 and v16 use GPLv3. Section 13 of [GPLv3](https://spdx.org/licenses/GPL-3.0-only.html) and AGPLv3 permits combining the two. Each part keeps its license. The network requirement applies to the combination, so include the corresponding source of GPLv3 code incorporated into it. An app-only archive may be insufficient. Frappe uses MIT. Preserve its notices when distributing it.

## Reference inventory

The app and its authored Desk JavaScript are AGPL-3.0-only. There are no separate vendored fonts or images in this revision. The following Python 3.12 development resolution is illustrative. Use the generated manifest for the actual delivery.

| Package | Version | Declared license | Files to check |
| --- | --- | --- | --- |
| bytegigs-daraja | 0.3.1 | Apache-2.0 | LICENSE and NOTICE |
| httpx | 0.29.0 | BSD-3-Clause | LICENSE.md |
| httpcore | 1.0.9 | BSD-3-Clause | LICENSE.md |
| anyio | 4.16.0 | MIT | LICENSE |
| h11 | 0.16.0 | MIT | LICENSE.txt |
| idna | 3.22 | BSD-3-Clause | LICENSE.md |
| certifi | 2026.11.20 | MPL-2.0 | LICENSE and certificate bundle provenance |
| typing_extensions | 4.16.0 | PSF-2.0 | LICENSE |

Frappe and ERPNext are prerequisites installed by Bench. Flit is a build tool. They are outside the app-only archive. Reassess the inventory if any are shipped.
