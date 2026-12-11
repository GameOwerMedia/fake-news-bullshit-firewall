# Shared module source: guru, trend, deepfake

The three modules of docs/modules.md are one code for the whole Bullshit Firewall family. FNBF and the Social Media Bullshit Firewall (SMBF) copy the same source, so that the same
input gives the same answer in both and a fix cannot drift apart. This repository keeps **copies**; the source lives in the family's shared folder (it is not a git repository and is not
published). **Do not edit a copied file here**: a fix is made in the shared source first, its hash table is regenerated, and both repositories are copied again in the same step.

## Source and copy

- Source release 1.0 (2026-12-11, the SMBF builder). The guru module was taken over from the Guru Bullshit Firewall (GBF) at commit `7f27e308` (read only; see NOTICE); `trend` and `deepfake` are new.
- The only difference between the source and a copy is the **repo prefix**: `bf_guru*`, `bf_trend` and `bf_deepfake` become `fnbf_guru*`, `fnbf_trend` and `fnbf_deepfake` in file names and in imports.
  The copy script does exactly this and nothing else, and checks it (`copy_to_repo.py --prefix fnbf --scripts ... --tests ... --check`, exit 1 when a copy differs). It is not copied into the repositories.
- The three rule packs (`money-claims.json`, `funnel.json`, `testimonials.json`) and `trend.json` are copied byte for byte into `skills/fake-news-bullshit-firewall/scripts/rules/`. A module finds its rules in
  `rules/` next to it; after `pip install` they are at `<sys.prefix>/share/fnbf/rules` (declared in `pyproject.toml` as data files). `money-claims.json` is the same file, byte for byte, as the
  family's shared `money-claims.v1.json` (sha256 `2a5148c54ca9394432a94ac9ff3ab2b253b4b4a99366b9c95622bad364b8026f`).
- The tests of the source are copied with the same renaming (`tests/test_guru*.py`, `test_trend.py`, `test_deepfake.py`, with `make_shots.py` and the json fixtures in `tests/fixtures/`); `tests/helpers.py`
  has the `load` and `fresh` they need. They are pytest style, so the unittest suite runs them through `tests/test_shared_modules_pytest.py`.

## What is not in the shared code

The core imports nothing from `fnbf_*`, `smbf_*`, `gbf_*` or `aibf_*`; what a host has (OCR, exiftool) comes in as functions in `ctx`. FNBF's own part is `fnbf_modules.py` (bounded input, the `checks.spread` projection,
the claim drafts, the host tools), the commands and the MCP tools. GBF's own fetching, report builder, scale, cross-exam, MCP server and installers were **not** taken over, and the GBF scale parts are not a scale of FNBF.
The `domains` export keeps the GBF format byte for byte for valid input (headers still say "GBF" on purpose) and lists only valid public domain names; `tests/test_guru_domains.py` compares it with a stored GBF fixture, and with the live GBF module when `GBF_SCRIPTS_DIR`
points at the scripts folder of a GBF checkout.

## How the copy is checked

`tests/test_shared_modules.py` reads the table below and checks, offline: every row is a file that exists, its sha256 (LF form) equals the recorded copy hash, the module copies carry no network, process or login code (an import scan),
and the rule packs are byte-identical to the recorded source hash. When the environment variable `BF_SHARED_MODULES_DIR` names the shared `modules` folder, it also checks that each source file still has the recorded source hash
and that each copy is exactly the source with the prefix applied. A file that differs from the table fails the test: regenerate the table (and say why in the change log) only after the shared source was fixed.

## Hashes

sha256 over the LF form of each file. "version" is the `SOURCE_VERSION` of a module or the `version` of a rule pack.

| copy in this repository | kind | module | version | source sha256 | copy sha256 (LF form) |
|---|---|---|---|---|---|
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru.py` | code | guru | source v1 | `5d70e6e7d571cf56b3f9a7115dde85b551585d3bbc585fd8a6a319a22fb94661` | `b0975bdc0c6b35e7077cd92bb82fd7d7019dcc0f8aff5d6329dcae58f5208a6a` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru_business.py` | code | guru | - | `b34396f03e85bcc782528cdc9f8002fbd4163ce8d189e20e325154a48851a9e6` | `7345bc57562e036abbd77d2d6149922a337ea5ca6f300b7c1426384ba3cf0d13` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru_content.py` | code | guru | - | `b6591744eec7f95d0304ff0cb071238b51f37253a635bba121b178247223bb2e` | `cc61b41957cf4ade5bedbb6f519c8066a50ff88edcfe1f334cf6424b4f8cdb6d` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru_domains.py` | code | guru | - | `baf45241334d57c2275b02134a1c395bc1f906a9e7c407a2a34b7a2af46d93c0` | `d65c6ac462e3ede2fcd6c5fa3524b8f4e1068dcacd5d059e9d75856bf641847f` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru_funnel.py` | code | guru | - | `0b017c29fb6be770e95322f33b87e4a96eec4238f687940a98021baef83ea033` | `39bf9ad257ac25270789322752cbbaaf65175863a45bea0248785289a96e4c27` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru_money.py` | code | guru | - | `8b824b54564acc9f644351587d8f38bf37987557ff6839c4ef063da537984bcc` | `3bcab67f795a22b954892e0fbd9f956d3df55036dc359c24555a4f85c56044b3` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru_shot.py` | code | guru | - | `0ef36f7d63f9b4c04608105457a73d810ea09f2001cf512d22765fc89cb161ad` | `3adc2f14ad7d1edd8185c4a424e9ca17a7361c4e3819df96e5065d26e192bc28` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_guru_testimonials.py` | code | guru | - | `6a2121b593bed751e3d087de6d40ff450d0bdcb3eeb39748b2c9d1cbd684c5e8` | `fcdac6cbd4933e7498ad30e17ad87714ed4282589a0259464ef6a3c5b51bac65` |
| `skills/fake-news-bullshit-firewall/scripts/rules/funnel.json` | rules | guru | rules v1 | `12e46770f52f64a64d14e93a6b643e17893b380885c11bdb4122b83fdf69cd78` | `12e46770f52f64a64d14e93a6b643e17893b380885c11bdb4122b83fdf69cd78` |
| `skills/fake-news-bullshit-firewall/scripts/rules/money-claims.json` | rules | guru | rules v1 | `2a5148c54ca9394432a94ac9ff3ab2b253b4b4a99366b9c95622bad364b8026f` | `2a5148c54ca9394432a94ac9ff3ab2b253b4b4a99366b9c95622bad364b8026f` |
| `skills/fake-news-bullshit-firewall/scripts/rules/testimonials.json` | rules | guru | rules v1 | `989a6da0f98dc0bde9ef7f6202020717b4a75d28b65c015d5e5f769488b1a4a6` | `989a6da0f98dc0bde9ef7f6202020717b4a75d28b65c015d5e5f769488b1a4a6` |
| `tests/test_guru.py` | test | guru | - | `050688f44a8ce499c9d940e0d9a6f5a6c27faa4b214e3dd8ff1b48daf0bc547c` | `9b8a4bf1f4c120ca7074301986e54d6ca05a4aa25d624c603f50ed60dc1a8290` |
| `tests/test_guru_business.py` | test | guru | - | `754b23b18e9931af006a493347baa968b83332ea3f242eee8946dc762c1370d2` | `0792bb4a5cecd6ed9af1c86cd45f09c848949f624dfa0d6f94bae624d6c6c674` |
| `tests/test_guru_content.py` | test | guru | - | `08a5cd54561b571009ed152c58ded65cb96d71a8e97bfd9449e98e666c733312` | `45174faf076962036556f6c5bb9928d128f9e6ec41e88eb1ffd52a4525b11191` |
| `tests/test_guru_domains.py` | test | guru | - | `cb2575a7bceb4889f0d55aa4969c7e6a724b1394b760ac91c3b3505bd86143fe` | `2c32c98df6de1bbcbf23737a238b797901924b73ba406910453e10e2dea112c9` |
| `tests/test_guru_funnel.py` | test | guru | - | `7d9dc6b30447fc9ab23bf24109055188bcf3e031d357b131e01c1b05a97cf5a7` | `8cc689a41f66ff3c938cf23fd178de5642264bf449a8667eef3bd2049e171927` |
| `tests/test_guru_honest_control.py` | test | guru | - | `583d0c2c09f0689c474fe15eef3b8998c38ce1bc527a7cfd65dafedb26675463` | `181eba4ae104bfc924574ae51b188c3e11bb125a4ec3cd3e0ff7f7fc690e2680` |
| `tests/test_guru_money.py` | test | guru | - | `11aa78096173044ffec34c0eba618178d02dce78d12823bfdcf2b7934899ae0b` | `c2f56d2a44b22c7bdae854ec83f770801e253a2cbe7db75e21bca3e2ed98b2e7` |
| `tests/test_guru_shot.py` | test | guru | - | `6980515d5366a4697b5ccbe0d14a8a2df7b2bd5e4eca6fab21abaaff189aae1f` | `1fb21e1475d96d381104e0821f7cd056d1929b92dfdb40ec8703848701d7d8d2` |
| `tests/test_guru_testimonials.py` | test | guru | - | `604e1219f38ce24968dce1201f0a763f1240f01b25f01ba135dba18817f18448` | `60465cc5239408269905d1b0c44ecd610aa2d4937a6eab9ff3cf1e97507c7b17` |
| `tests/make_shots.py` | support | guru | - | `16b9aef10b5f2e3614d38aff3700ac032f541021b1512f7dc4d85f5e9e5bc799` | `16b9aef10b5f2e3614d38aff3700ac032f541021b1512f7dc4d85f5e9e5bc799` |
| `tests/fixtures/domains_export_gbf.v1.json` | fixture | guru | - | `ec42ad6041f51264ce62d6451c148ab3850d72175914eb26c1dcae9ce3623941` | `ec42ad6041f51264ce62d6451c148ab3850d72175914eb26c1dcae9ce3623941` |
| `tests/fixtures/money_golden.v1.json` | fixture | guru | - | `c8a4cf041f2797df4341b69946fc99aa5a6cb907210c51f68284cc42d4cbb552` | `c8a4cf041f2797df4341b69946fc99aa5a6cb907210c51f68284cc42d4cbb552` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_trend.py` | code | trend | source v1 | `217b0b8f41e6ae3b22102759e4bec262973182cd335bda1232896b8ae38ea4bb` | `53bab3b88aa726c80038f4dfd42f0824697fd3aaf83773c1f67cec220a1ce99c` |
| `skills/fake-news-bullshit-firewall/scripts/rules/trend.json` | rules | trend | rules v1 | `095348efafa8535f43722f710bda26d07944df0daf5817431f8e46ff9d20b313` | `095348efafa8535f43722f710bda26d07944df0daf5817431f8e46ff9d20b313` |
| `tests/test_trend.py` | test | trend | - | `40889249ddc841420f51d2567ef6efb9d47b36b10969ec1253861dc477c52789` | `4691b9e4bffbd17ca5fb78d72fc96bb9eea827a604f28792617393aa4f5019c1` |
| `skills/fake-news-bullshit-firewall/scripts/fnbf_deepfake.py` | code | deepfake | source v1 | `05518a6e38699a40d26ee70923ca6f5cc975ad136b33110e1c3932891d460ce9` | `0816407114005feb4da717d7fdac3224a58be4c15aaee5b42f1a5281f63d1744` |
| `tests/test_deepfake.py` | test | deepfake | - | `184f168df23dfe762d62625aa2f71401819a54939a19fbbc97b82304c9ff9bb5` | `98a6dcd2dade7403933d8ab6272db84cde551a99c7f38c7e7425d1943d6dd272` |
