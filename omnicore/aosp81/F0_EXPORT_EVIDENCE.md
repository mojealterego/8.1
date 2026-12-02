# F0-EXP-001 — resolved repo manifest export contract

Date 2026-12-02. Base main 462225794b16dc27fa006922a79e5f8e3a58dc7b. Mode HYBRID: actual production parser, deterministic source-derived XML serialization model and native Git/filesystem in existing regression. No new branch. No full repo CLI run or complete AOSP checkout.

## Source and model
Inspected GerritCodeReview/git-repo manifest_xml.py v1.12.37 (blob 9c882af69e361b7744e822eae2170bcde4659d1f, Save/_RemoteToXml) and v2.54 (blob 60d126fb497c56abb4ec99ba91a0ffcded8c1be1, ToXml/_RemoteToXml). Official AOSP release default.xml at android-8.1.0_r1 (blob db59d0d1005e159ea18559d744e9635e6a02883f) has 600 projects, 8 notdefault, one repo-hooks declaration for platform/tools/repohooks/pre-upload, no manifest-server or submanifest. The model generates 600 synthetic project identities, deterministic SHA1 fixture revisions, implicit path/remote fields, sorted export order, release metadata and copy/link declarations. Filtering removes eight projects. This is not a serialization of the 600 actual upstream projects and does not execute the upstream exporter. Existing Git/filesystem tests run actual Git; transport substitutions remain test-only.

## Implementation and policy
Require flat resolved root, expected hook metadata, trusted remote envelope, release-consistent default revision and upstream/dest-branch metadata, recognized project attributes and exact copy/link child fields. Accept modeled legacy and modern formats. Unsupported nested manifests and manifest-server are rejected by design. This is a conservative AOSP-release-specific read-only gate, not a general repo manifest interpreter. No hook execution or remote sync. Real repo CLI compatibility is not established by this model; variants outside the tested contract may be rejected.

## Verification
Linux x86_64; Python 3.13.5; Git 2.47.3. All unchanged local dependencies and eight prior fixture/test files plus canonical XML reconstructed from prior package and connector results, Git blob hashes checked against the base.
- base preflight.py b955cfd4df1f8179b0e67e9a2461fb45d95d3d5b
- git_checkout.py 9be3effd28c992bcae350ab7b94db31551fa5444
- release_provenance.py c1e5c025c6a973ce3dd7e3b7f31a3f3e1e7e8f95
- materialization.py 798d249e0b8d5fd837d746eb295830bd14d717c7
- omnicore.xml c796b847ba0bb39d7789ff74ee819c9e6e3b364a
- test_git_checkout.py 1334b3a74d503eb6aa54c9723119a7db0da9669f
- test_preflight.py c5b68506c350491bc634e33896f17523903a92b6
- test_locked_manifest.py 276a3a73f5da7cfc0f7d6d15f3b3d281552cc7ba
- test_source_inventory.py 5925e1273c254f3db114498c2da9d248004ab275
- test_release_provenance.py 1d06c7ea428b2360c16757db3a384ba3c70d6ee8
- test_materialization.py e1e6c97923f4c9e0feadd1ea86eb5f7e2a91806d
- test_materialization_integration.py 9251ce732984b5de91436d97279b4e673f973a14

Working directory reconstructed omnicore/aosp81; unittest method names are test IDs.
- RED: python3 -m unittest discover -s tests -p test_repo_export_contract.py -v — 10 methods, 15 failed subtests, exit 1, 0.210s.
- GREEN: same command — 10 methods, exit 0, 0.140s.
- Intermediate regression of materialization and export: 30 methods, exit 0, 0.705s.
- All eight F0 suites: python3 -m unittest discover -s tests -v — 72 methods, 0 failures/errors, exit 0, 1.067s. This is not the complete AOSP/project suite.
- python3 -m py_compile *.py tests/*.py — exit 0.
- python3 preflight.py --manifest omnicore.xml — F0_MANIFEST_ONLY PASS.
- No RNG used in the export fixture; deterministic SHA1 from path bytes.

Tested Git blobs:
preflight.py fc658288bc7ffe31ce9b1c7ed7622e549ee57d0c
tests/test_repo_export_contract.py fe9a286c87bc98bc10f5dba32e335b5ed3390e05

SHA256:
239d5ffe96ca794c53203d3770ffff849509d135fe7cc788bbd6f2d2595bd228  preflight.py
34742ac6c092c2d526d39a73b0d06489246cfeb8a1a79d81715b25905014bc8f  tests/test_repo_export_contract.py
cce318475774bf29abbd68c13aab1d986d1ba662be7361b5cd5a899edd8bc175  red.log
18260a23f7c51243088e7c107a590fbd6330de16182acd249d4ab137537def1e  green.log
8ec0faa5d63a80ad4af8c05db3c6ff3988e965cd3f2970a055f5593d7e6dd865  regression-local.log
983ebbd29719ec68c8638bde5584601ab7a6acfe163161cd2151f4b8260dac5d  regression-72.log

PASS for the tested F0-EXP-001 serialization/security contract and F0 regression. The remaining F0 build-host baseline and final audit are not started here. No actual upstream revision collection, no real repo CLI execution, no native Android build and no F1 work. Direct git access failed DNS; publication via GitHub connector.
