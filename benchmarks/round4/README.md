# Full Python decoding on 90 held-out files

**Preliminary results for bloodjson 0.4.0.** The 1.5× target against orjson was missed overall. The largest improvements came on tabular datasets. Schema files were slower than orjson. The tables report throughput relative to each named decoder. A number above 1 means bloodjson processed more documents per second.

| Compared with | Bytes | Wins | ≥1.5× | Text | Wins | ≥1.5× |
|---|---:|---:|---:|---:|---:|---:|
| bloodjson 0.3.0 | 1.203× | 66/90 | 23 | 1.211× | 63/90 | 24 |
| orjson 3.13.0 | 1.036× | 36/90 | 10 | 1.040× | 39/90 | 11 |
| pysimdjson 8.0.0 | 1.553× | 88/90 | 40 | 1.580× | 89/90 | 41 |
| python-rapidjson 1.26 | 2.418× | 90/90 | 90 | 2.345× | 90/90 | 90 |
| stdlib json 3.12.14 | 2.666× | 90/90 | 90 | 2.560× | 90/90 | 90 |
| Same binary control | 0.999× | 44/90 | 0 | 1.003× | 46/90 | 0 |

| Source | Bytes vs orjson | Wins | ≥1.5× | Bytes vs 0.3.0 | Wins | ≥1.5× |
|---|---:|---:|---:|---:|---:|---:|
| Vega Datasets | 1.251× | 36/45 | 10 | 1.462× | 43/45 | 23 |
| SchemaStore | 0.859× | 0/45 | 0 | 0.990× | 23/45 | 0 |

## Method and limits

The [manifest](inputs.json) and [original plan](protocol.txt) were hashed
before tuning. The test includes every top-level JSON file in Vega Datasets'
data folder and 45 SchemaStore schemas selected by Git blob ID. Both revisions
are pinned. The [decoder build](build.sha) was frozen before fetching any of
the 90 files. No decoder changes followed the run.

To finish sooner, the [shortened plan](quick.txt) reduced 19 samples targeting
25 ms to nine samples targeting 1 ms. It kept all five seeds for bytes, used
one for text and omitted first-use tests. Short samples are noisy, particularly
on large documents. The identical-binary control shows the variation from
timing two independent imports of the same build. No outliers were discarded.

Each decoder ran its normal eager `loads` on the same original UTF-8 bytes or
decoded text with construction and release of the entire result inside
[the existing timer](../bench.py). The timer disables cyclic GC. It shuffles
decoder order after validation and calibration, so these are warm calls.
Every output matched strict UTF-8 Python JSON decoding, including types, key
order and float bits. Separate checks covered independent mutable containers.
There were no exclusions. The raw [samples](samples.zip) include per-trial
loop counts, hashes, software versions and all timings. For each file divide
the comparison decoder's median time by bloodjson's median time for each
trial, then take the median of those ratios. The aggregate is a geometric
mean with equal weight per file.

The host used Linux x86-64, Xeon Platinum 8573C and CPython 3.12.14.
Blood 0.0.24 targeted a generic CPU. Both the Blood executable and the
Python extension passed 95 required accepts and 188 required rejections in
JSONTestSuite. There are 35 additional implementation-defined cases.

## Reproduction

Run `python benchmarks/round4/summary.py` to summarize the recorded samples.
For fresh timings, use the versions in the table, install the build dependencies
described in the [project documentation](../../README.md), and start in a Git
checkout of the source root with the preceding revision available.

```sh
mkdir -p build/old build/trial
git archive 8f1a29ef6fea5a22af51fb8c3b0bcf12d19bc88f2b2190f42c012b93155246e6 | tar -x -C build/old
(cd build/old && python setup.py build_ext --force --inplace)
python setup.py build_ext --force --inplace
cp -R build/old/python/bloodjson build/trial/previous
cp -R python/bloodjson build/trial/twin
export PYTHONPATH="$PWD/python:$PWD/build/trial"
python benchmarks/round4/fetch.py build/heldout
for seed in 8259 27182 31415 1729 65537; do
  PYTHONHASHSEED=$seed python benchmarks/round4/quick.py build/heldout bytes build/trial/bytes-$seed.json
done
PYTHONHASHSEED=8259 python benchmarks/round4/quick.py build/heldout str build/trial/str-8259.json
python benchmarks/round4/summary.py build/trial
```

The CPU assignments in `quick.py` require Linux logical CPUs 0 through 4.
Build hashes can vary with compiler versions, paths and debug information.

## Per-file throughput

All numbers are ratios. The final column uses text input. The other columns use bytes.

| File | 0.3.0 | orjson | simdjson | rapidjson | json | Control | orjson (text) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `vega/annual-precip.json` | 1.082 | 0.983 | 1.205 | 2.139 | 2.258 | 1.021 | 0.871 |
| `vega/anscombe.json` | 1.404 | 1.271 | 1.675 | 2.401 | 2.876 | 1.015 | 1.185 |
| `vega/barley.json` | 1.638 | 1.389 | 2.076 | 3.448 | 3.501 | 0.962 | 1.404 |
| `vega/budget.json` | 1.620 | 1.081 | 1.774 | 2.299 | 2.122 | 0.991 | 1.175 |
| `vega/budgets.json` | 1.664 | 1.204 | 1.965 | 3.203 | 3.338 | 1.008 | 1.271 |
| `vega/burtin.json` | 1.560 | 1.288 | 2.060 | 2.939 | 3.509 | 1.073 | 1.259 |
| `vega/cars.json` | 1.809 | 1.509 | 2.624 | 4.020 | 3.729 | 1.005 | 1.591 |
| `vega/countries.json` | 1.109 | 1.073 | 1.709 | 2.549 | 2.604 | 0.945 | 1.065 |
| `vega/crimea.json` | 1.431 | 1.168 | 2.011 | 3.014 | 3.414 | 0.972 | 1.229 |
| `vega/driving.json` | 1.504 | 1.301 | 2.081 | 3.048 | 3.358 | 1.083 | 1.285 |
| `vega/earthquakes.json` | 0.955 | 0.977 | 1.644 | 2.175 | 2.106 | 0.956 | 0.917 |
| `vega/flare-dependencies.json` | 1.843 | 1.172 | 1.942 | 3.225 | 3.301 | 1.030 | 1.101 |
| `vega/flare.json` | 1.316 | 0.972 | 1.533 | 2.486 | 2.514 | 1.020 | 1.016 |
| `vega/flights-10k.json` | 1.580 | 1.481 | 1.998 | 2.976 | 2.994 | 1.164 | 1.379 |
| `vega/flights-200k.json` | 1.427 | 1.486 | 2.287 | 3.186 | 3.039 | 0.940 | 1.508 |
| `vega/flights-20k.json` | 1.584 | 1.390 | 1.977 | 2.966 | 2.779 | 0.989 | 1.360 |
| `vega/flights-2k.json` | 1.597 | 1.445 | 2.080 | 3.172 | 2.975 | 1.009 | 1.434 |
| `vega/flights-5k.json` | 1.741 | 1.393 | 2.038 | 2.998 | 2.808 | 1.006 | 1.396 |
| `vega/football.json` | 1.903 | 1.786 | 2.654 | 3.972 | 3.974 | 1.032 | 1.707 |
| `vega/gallery-examples.json` | 1.487 | 1.553 | 2.083 | 3.749 | 4.974 | 0.991 | 1.503 |
| `vega/gapminder.json` | 1.632 | 1.646 | 2.550 | 3.963 | 3.930 | 0.992 | 1.638 |
| `vega/income.json` | 2.090 | 1.921 | 2.837 | 4.152 | 4.211 | 0.994 | 2.106 |
| `vega/jobs.json` | 1.806 | 1.473 | 2.179 | 4.024 | 3.793 | 1.008 | 1.451 |
| `vega/londonBoroughs.json` | 1.122 | 0.873 | 1.170 | 1.767 | 1.733 | 1.003 | 0.822 |
| `vega/londonCentroids.json` | 1.273 | 1.131 | 1.696 | 5.090 | 5.256 | 0.962 | 1.153 |
| `vega/londonTubeLines.json` | 1.160 | 0.901 | 1.198 | 1.904 | 1.854 | 0.993 | 0.918 |
| `vega/miserables.json` | 1.433 | 1.194 | 1.927 | 3.208 | 3.383 | 0.970 | 1.278 |
| `vega/monarchs.json` | 1.008 | 0.866 | 1.634 | 2.176 | 2.771 | 0.987 | 0.906 |
| `vega/movies.json` | 1.578 | 1.665 | 2.721 | 4.085 | 4.909 | 1.020 | 1.661 |
| `vega/normal-2d.json` | 1.524 | 1.079 | 1.158 | 4.839 | 4.794 | 1.008 | 1.147 |
| `vega/obesity.json` | 1.345 | 1.120 | 1.869 | 2.696 | 2.902 | 0.977 | 1.147 |
| `vega/ohlc.json` | 1.520 | 1.395 | 2.124 | 3.450 | 3.793 | 0.954 | 1.411 |
| `vega/penguins.json` | 2.042 | 1.753 | 2.682 | 4.059 | 4.336 | 1.051 | 1.755 |
| `vega/platformer-terrain.json` | 2.201 | 1.850 | 2.579 | 4.620 | 4.497 | 0.952 | 1.812 |
| `vega/political-contributions.json` | 2.134 | 1.884 | 3.509 | 5.387 | 5.690 | 0.984 | 1.862 |
| `vega/population.json` | 1.784 | 1.344 | 2.205 | 3.597 | 3.814 | 1.029 | 1.305 |
| `vega/udistrict.json` | 1.479 | 1.164 | 1.855 | 2.795 | 2.917 | 1.048 | 1.269 |
| `vega/unemployment-across-industries.json` | 1.689 | 1.737 | 2.822 | 3.846 | 3.880 | 1.007 | 1.703 |
| `vega/uniform-2d.json` | 1.423 | 1.029 | 1.040 | 4.631 | 4.616 | 0.938 | 1.012 |
| `vega/us-10m.json` | 1.034 | 0.910 | 1.142 | 1.600 | 1.548 | 0.964 | 0.914 |
| `vega/us-state-capitals.json` | 1.409 | 1.228 | 1.918 | 2.848 | 3.133 | 1.003 | 1.185 |
| `vega/volcano.json` | 1.041 | 0.824 | 1.205 | 3.347 | 3.777 | 1.042 | 0.721 |
| `vega/weekly-weather.json` | 0.864 | 0.784 | 1.378 | 2.117 | 2.193 | 0.985 | 0.814 |
| `vega/wheat.json` | 1.360 | 1.160 | 1.882 | 2.856 | 3.125 | 0.968 | 1.151 |
| `vega/world-110m.json` | 1.140 | 1.006 | 1.211 | 1.673 | 1.614 | 1.026 | 0.932 |
| `schemas/abc-clinical-demand-forecast-5.3.0.json` | 0.909 | 0.982 | 1.338 | 2.169 | 2.632 | 1.019 | 1.008 |
| `schemas/abc-supply-plan-9.0.0.json` | 0.884 | 0.914 | 1.433 | 2.730 | 3.337 | 1.037 | 0.813 |
| `schemas/all-contributors.json` | 0.934 | 0.741 | 1.148 | 1.750 | 1.903 | 0.970 | 0.831 |
| `schemas/allstar-binary.json` | 0.999 | 0.854 | 1.183 | 1.811 | 2.146 | 0.986 | 0.864 |
| `schemas/any.json` | 0.961 | 0.820 | 1.741 | 1.578 | 2.805 | 0.988 | 0.774 |
| `schemas/azure-deviceupdate-update-manifest-4.json` | 1.058 | 0.886 | 1.263 | 1.910 | 2.061 | 1.021 | 0.879 |
| `schemas/base.json` | 1.054 | 0.820 | 1.000 | 1.674 | 1.696 | 0.981 | 0.830 |
| `schemas/bosh-cpi-config.json` | 1.060 | 0.828 | 1.309 | 1.852 | 2.372 | 0.935 | 0.767 |
| `schemas/cdk.json` | 0.980 | 0.852 | 1.600 | 1.886 | 2.692 | 1.005 | 0.858 |
| `schemas/cinnamon-spice.info.json` | 1.006 | 0.788 | 1.251 | 1.860 | 2.191 | 1.046 | 0.761 |
| `schemas/contextive-glossary.json` | 0.939 | 0.837 | 1.248 | 1.788 | 2.055 | 1.012 | 0.818 |
| `schemas/creatomic.json` | 1.027 | 0.785 | 1.251 | 1.719 | 2.045 | 0.998 | 0.672 |
| `schemas/drupal-libraries.json` | 0.929 | 0.777 | 1.128 | 1.557 | 1.819 | 0.965 | 0.761 |
| `schemas/enonic-xp-form-fragment-8.0.0.json` | 1.046 | 0.986 | 1.431 | 2.084 | 2.010 | 1.023 | 0.967 |
| `schemas/enonic-xp-site-8.0.0-B4.json` | 1.005 | 0.766 | 1.156 | 1.561 | 1.805 | 1.013 | 0.842 |
| `schemas/expo-38.0.0.json` | 0.873 | 0.934 | 1.278 | 2.673 | 3.635 | 1.007 | 0.966 |
| `schemas/expo-52.0.0.json` | 0.914 | 0.948 | 1.285 | 2.399 | 3.151 | 0.999 | 0.966 |
| `schemas/jovo-language-model.json` | 1.044 | 0.825 | 1.179 | 1.616 | 1.767 | 0.998 | 0.846 |
| `schemas/jreleaser-1.15.0.json` | 0.917 | 0.985 | 1.336 | 1.780 | 1.704 | 0.997 | 1.000 |
| `schemas/jsdoc-1.0.0.json` | 1.002 | 0.844 | 1.188 | 1.875 | 2.049 | 0.998 | 0.869 |
| `schemas/json-patch.json` | 1.033 | 0.862 | 1.368 | 1.890 | 2.228 | 1.016 | 0.865 |
| `schemas/lerna.json` | 0.941 | 0.863 | 1.186 | 1.766 | 2.145 | 0.991 | 0.886 |
| `schemas/maturin.json` | 1.044 | 0.863 | 1.234 | 2.038 | 1.974 | 1.012 | 0.966 |
| `schemas/minecraft-trim-material.json` | 1.073 | 0.896 | 1.634 | 1.976 | 2.730 | 0.999 | 0.848 |
| `schemas/mocharc.json` | 1.054 | 0.936 | 1.364 | 1.960 | 2.275 | 1.000 | 0.914 |
| `schemas/modernizrrc.json` | 1.012 | 0.781 | 0.973 | 1.549 | 1.758 | 0.967 | 0.802 |
| `schemas/npm-badges.json` | 1.070 | 0.833 | 1.239 | 1.845 | 2.113 | 1.004 | 0.878 |
| `schemas/okf-0.2.json` | 1.004 | 0.845 | 1.183 | 2.071 | 2.241 | 1.001 | 0.862 |
| `schemas/paper-plugin.json` | 1.052 | 0.778 | 1.137 | 1.635 | 1.856 | 1.000 | 0.796 |
| `schemas/partial-fusion-pack-metadata.json` | 0.995 | 0.796 | 1.296 | 1.780 | 2.504 | 0.988 | 0.750 |
| `schemas/periphery.json` | 0.941 | 0.768 | 1.104 | 1.798 | 2.122 | 0.981 | 0.818 |
| `schemas/project-1.0.0-beta6.json` | 1.041 | 0.939 | 1.246 | 1.802 | 2.112 | 0.992 | 0.903 |
| `schemas/project-1.0.0-beta8.json` | 0.941 | 0.904 | 1.262 | 1.945 | 2.033 | 0.980 | 0.984 |
| `schemas/pull-request-labeler.json` | 1.036 | 0.810 | 1.283 | 1.800 | 2.041 | 1.030 | 0.814 |
| `schemas/sarif-2.0.0-csd.2.beta.2018-10-10.json` | 0.938 | 0.905 | 1.360 | 1.994 | 1.884 | 1.035 | 0.903 |
| `schemas/sarif-external-property-file-2.1.0-rtm.1.json` | 1.087 | 0.956 | 1.345 | 2.002 | 2.296 | 1.030 | 1.009 |
| `schemas/slack-app-manifest.json` | 1.133 | 0.959 | 2.640 | 2.157 | 5.228 | 1.012 | 0.922 |
| `schemas/solarxy-config.json` | 1.023 | 0.854 | 1.240 | 2.303 | 3.307 | 0.974 | 0.862 |
| `schemas/tombi.json` | 0.903 | 0.884 | 1.215 | 2.216 | 2.595 | 0.952 | 0.937 |
| `schemas/traefik-v2.json` | 0.942 | 0.907 | 1.338 | 2.043 | 1.799 | 1.020 | 0.948 |
| `schemas/traefik-v3-file-provider.json` | 0.923 | 0.878 | 1.269 | 1.880 | 1.778 | 1.014 | 0.926 |
| `schemas/traefik-v3.json` | 0.940 | 0.849 | 1.231 | 1.864 | 1.613 | 0.938 | 0.862 |
| `schemas/typo3.json` | 1.031 | 0.827 | 1.158 | 1.777 | 1.809 | 0.981 | 0.885 |
| `schemas/unist.json` | 0.962 | 0.872 | 1.305 | 2.033 | 2.570 | 0.961 | 0.899 |
| `schemas/vs-nesting.json` | 0.956 | 0.813 | 1.184 | 1.667 | 2.128 | 1.043 | 0.859 |
