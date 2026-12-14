# Scoreboard

```
Ground truth: measurements/labels/truth.csv (516 photos)
Photo set: MISSING (data/vin)
Scored on: the frozen test split, 156 photos (measurements/labels/split.csv)

run                              role       platform            mem  cpu vis photos   err  exact  w/in1 cwrong retake    p50    p95   init   rss    pkg  $/1000  exact by source
bench-api-default                baseline   bench-api          3008 1.70   -    516  0.0%  35.9%  40.4%  19.2%  69.9%    922   2982    720  1226      -  0.0578  inspection 27.8% web 40.2%
standin-fc-doctr-1536            baseline   standin-fakecloud  1536 0.87   1    516  3.2%  23.1%  29.5%   0.6%  98.1%   2783   4872   4420  1608 1632.0  0.0771  inspection 20.4% web 24.5%
standin-fc-doctr-2048            baseline   standin-fakecloud  2048 1.16   2    516  0.2%  23.1%  29.5%   1.3%  97.4%   3037   5538   4470  1928 1632.0  0.1147  inspection 20.4% web 24.5%
standin-fc-doctr-3008            baseline   standin-fakecloud  3008 1.70   2    516  0.0%  23.1%  29.5%   1.3%  97.4%   1592   3277   2934  2380 1632.0  0.0902  inspection 20.4% web 24.5%
standin-fc-doctr-4096            baseline   standin-fakecloud  4096 2.31   3    516  0.0%  23.1%  29.5%   1.3%  97.4%   1231   2559   2567  2375 1632.0  0.0967  inspection 20.4% web 24.5%
standin-fc-easyocr-2048          baseline   standin-fakecloud  2048 1.16   2    516  2.1%  20.5%  31.4%   0.6%  98.1%   3746  22871   4342  2173 2697.5  0.3279  inspection 20.4% web 20.6%
standin-fc-easyocr-2560          baseline   standin-fakecloud  2560 1.45   2    516  0.6%  19.9%  30.8%   1.3%  97.4%   2844  17185   4234  2683 2697.5  0.3097  inspection 20.4% web 19.6%
standin-fc-easyocr-3008          baseline   standin-fakecloud  3008 1.70   2    516  0.2%  20.5%  31.4%   1.3%  97.4%   2389  14325   4186  3022 2697.5  0.3088  inspection 20.4% web 20.6%
standin-fc-easyocr-4096          baseline   standin-fakecloud  4096 2.31   3    516  0.0%  20.5%  31.4%   1.3%  97.4%   1994  11560   3946  3556 2697.5  0.3315  inspection 20.4% web 20.6%
standin-fc-paddle-2048           baseline   standin-fakecloud  2048 1.16   2    516  3.6%  56.4%  63.5%   1.9%  84.6%   2855  14768   3910  2277 2781.9  0.1761  inspection 31.5% web 69.6%
standin-fc-paddle-2560           baseline   standin-fakecloud  2560 1.45   2    516  0.0%  57.7%  64.7%   2.6%  82.7%   2045  10226   3250  2733 2781.9  0.1596  inspection 35.2% web 69.6%
standin-fc-paddle-3008           baseline   standin-fakecloud  3008 1.70   2    516  0.0%  57.7%  64.7%   2.6%  82.7%   1685   8343   2846  2799 2781.9  0.1528  inspection 35.2% web 69.6%
standin-fc-paddle-4096           baseline   standin-fakecloud  4096 2.31   3    516  0.0%  57.7%  64.7%   2.6%  82.7%   2303  10114   3341  2733 2781.9  0.2500  inspection 35.2% web 69.6%
standin-fc-pc-reader-2048        baseline   standin-fakecloud  2048 1.16   2    516  0.0%  70.5%  78.8%   1.3%  51.9%   5103  12092    933  1385 1268.0  0.1958  inspection 66.7% web 72.5%
standin-fc-pc-reader-3008        baseline   standin-fakecloud  3008 1.70   2    516  0.0%  70.5%  78.8%   1.3%  51.9%   3149   7276    861  1239 1268.0  0.1760  inspection 66.7% web 72.5%
standin-fc-pc-reader-4096        baseline   standin-fakecloud  4096 2.31   3    516  0.0%  70.5%  78.8%   1.3%  51.9%   2254   5717    844  1374 1268.0  0.1807  inspection 66.7% web 72.5%
standin-fc-pc-reader-512         baseline   standin-fakecloud   512 0.29   1    516  3.9%  69.2%  77.6%   0.6%  53.8%  19287  45596   2091   573 1268.0  0.1857  inspection 63.0% web 72.5%
standin-fc-rapid-2048            baseline   standin-fakecloud  2048 1.16   2    516  0.2%  51.9%  57.1%   1.9%  87.8%   4261  11394   9324  2060 1254.2  0.1653  inspection 35.2% web 60.8%
standin-fc-rapid-3008            baseline   standin-fakecloud  3008 1.70   2    516  0.0%  51.9%  57.1%   1.9%  87.8%   2862   7251   5954  2412 1254.2  0.1570  inspection 35.2% web 60.8%
standin-fc-rapid-4096            baseline   standin-fakecloud  4096 2.31   3    516  0.0%  51.9%  57.1%   1.9%  87.8%   1883   6073   4984  2188 1254.2  0.1689  inspection 35.2% web 60.8%
standin-fc-rapid-768             baseline   standin-fakecloud   768 0.43   1    516  0.8%  51.3%  56.4%   1.9%  88.5%  11458  30331  24526   828 1254.2  0.1697  inspection 35.2% web 59.8%
standin-fc-rapid-v4-2048         baseline   standin-fakecloud  2048 1.16   2    516  0.2%  53.2%  59.6%   3.2%  84.0%   3543  11129   7399  2041 1282.8  0.1503  inspection 38.9% web 60.8%
standin-fc-rapid-v4-3008         baseline   standin-fakecloud  3008 1.70   2    516  0.2%  53.2%  59.6%   3.2%  84.0%   2181   7548   5405  3050 1282.8  0.1416  inspection 38.9% web 60.8%
standin-fc-rapid-v4-4096         baseline   standin-fakecloud  4096 2.31   3    516  0.0%  53.2%  59.6%   3.2%  84.0%   1446   4951   4404  2853 1282.8  0.1301  inspection 38.9% web 60.8%
standin-fc-rapid-v4-640          baseline   standin-fakecloud   640 0.36   1    516  4.4%  53.2%  59.6%   1.3%  85.9%  12580  40752  26283   703 1282.8  0.1602  inspection 38.9% web 60.8%
standin-fc-tesseract-192         baseline   standin-fakecloud   192 0.11   1    516  0.0%  14.1%  14.7%   0.0%  98.7%   3894  14342   3914   160 1199.0  0.0182  inspection 22.2% web 9.8%
standin-fc-tesseract-2048        baseline   standin-fakecloud  2048 1.16   2    516  0.0%  14.1%  14.7%   0.0%  98.7%    399   1636    779   161 1199.0  0.0211  inspection 22.2% web 9.8%
standin-fc-tesseract-3008        baseline   standin-fakecloud  3008 1.70   2    516  0.0%  14.1%  14.7%   0.0%  98.7%    358   1391    726   160 1199.0  0.0285  inspection 22.2% web 9.8%
standin-fc-tesseract-4096        baseline   standin-fakecloud  4096 2.31   3    516  0.0%  14.1%  14.7%   0.0%  98.7%    405   1538    725   162 1199.0  0.0418  inspection 22.2% web 9.8%
standin-fc-cand-7cfa5350-1024    candidate  standin-fakecloud  1024 0.58   1    516  0.0%  69.9%  80.8%   0.6%  64.1%    711   3736    568   132  427.2  0.0243  inspection 63.0% web 73.5%
standin-fc-cand-7cfa5350-128     candidate  standin-fakecloud   128 0.07   1    516  0.0%  67.9%  76.9%   0.0%  66.0%   6063  13861   1424    97  427.2  0.0150  inspection 55.6% web 74.5%
standin-fc-cand-7cfa5350-1536    candidate  standin-fakecloud  1536 0.87   1    516  0.0%  69.9%  80.1%   0.6%  64.1%    447   3012    490   129  427.2  0.0273  inspection 63.0% web 73.5%
standin-fc-cand-7cfa5350-1769    candidate  standin-fakecloud  1769 1.00   1    516  0.0%  69.9%  81.4%   0.6%  64.1%    396   2384    512   133  427.2  0.0249  inspection 63.0% web 73.5%
standin-fc-cand-7cfa5350-192     candidate  standin-fakecloud   192 0.11   1    516  0.0%  67.3%  76.3%   0.6%  65.4%   4265  12561   1020    98  427.2  0.0183  inspection 55.6% web 73.5%
standin-fc-cand-7cfa5350-2048    candidate  standin-fakecloud  2048 1.16   2    516  0.0%  69.9%  81.4%   0.6%  64.1%    386   2223    490   133  427.2  0.0273  inspection 63.0% web 73.5%
standin-fc-cand-7cfa5350-256     candidate  standin-fakecloud   256 0.14   1    516  0.0%  68.6%  78.2%   0.0%  66.0%   2203   3741   1392   122  427.2  0.0098  inspection 55.6% web 75.5%
standin-fc-cand-7cfa5350-3008    candidate  standin-fakecloud  3008 1.70   2    516  0.0%  69.9%  81.4%   0.6%  64.1%    342   1825    470   165  427.2  0.0330  inspection 63.0% web 73.5%
standin-fc-cand-7cfa5350-320     candidate  standin-fakecloud   320 0.18   1    516  0.0%  68.6%  78.2%   0.0%  66.0%   1733   2981   1341   127  427.2  0.0097  inspection 55.6% web 75.5%
standin-fc-cand-7cfa5350-384     candidate  standin-fakecloud   384 0.22   1    516  0.0%  68.6%  78.2%   0.0%  66.0%   1437   2670    987   126  427.2  0.0098  inspection 55.6% web 75.5%
standin-fc-cand-7cfa5350-4096    candidate  standin-fakecloud  4096 2.31   3    516  0.0%  69.9%  81.4%   0.6%  64.1%    344   1923    559   166  427.2  0.0471  inspection 63.0% web 73.5%
standin-fc-cand-7cfa5350-512     candidate  standin-fakecloud   512 0.29   1    516  0.0%  69.2%  81.4%   0.0%  66.0%   1259   3862    886   129  427.2  0.0146  inspection 61.1% web 73.5%
standin-fc-cand-7cfa5350-640     candidate  standin-fakecloud   640 0.36   1    516  0.0%  69.9%  78.8%   0.6%  65.4%    968   3947    748   129  427.2  0.0180  inspection 61.1% web 74.5%
standin-fc-cand-7cfa5350-768     candidate  standin-fakecloud   768 0.43   1    516  0.0%  71.2%  80.1%   0.6%  65.4%    784   3784    709   132  427.2  0.0195  inspection 63.0% web 75.5%
browser-candidate-wasm-auto-chro historical browser               -    -   4    237  0.0%      -      -      -      -   1297   4221   2097   472   27.6       -  
browser-candidate-wasm-auto-fire historical browser               -    -   8     40  0.0%      -      -      -      -   1711   6733   1193     -   27.6       -  
browser-candidate-wasm-fast-1c5e historical browser               -    -   4    237  0.0%      -      -      -      -    921   2981   1163   443   41.1       -  
browser-candidate-wasm-fast-7cfa historical browser               -    -   4    237  0.0%      -      -      -      -    978   3588   1405   452   41.2       -  
browser-candidate-wasm-full-1c5e historical browser               -    -   4    237  0.0%      -      -      -      -    954   4544   1041   457   41.1       -  
browser-candidate-wasm-mid-1c5ef historical browser               -    -   4    237  0.0%      -      -      -      -    913   3119   1250   453   41.1       -  
browser-candidate-wasm-rust-chro historical browser               -    -   4    237  0.0%      -      -      -      -     20    112   1004   453   41.0       -  
browser-candidate-wasm-rust-chro historical browser               -    -   4    237  0.0%      -      -      -      -     19    638   1109   925   41.0       -  
browser-rapid-v4-wasm-auto-chrom historical browser               -    -   4    237  0.0%      -      -      -      -   1079   6770   1090   705   29.8       -  
browser-rapid-v6small-wasm4-chro historical browser               -    -   -    237  0.0%      -      -      -      -   1815   9226    889   775    0.0       -  
browser-rapid-wasm-1-chromium160 historical browser               -    -   4    237  0.0%      -      -      -      -   1434   7476    969   794   44.6       -  
browser-rapid-wasm-auto-chromium historical browser               -    -   4    237  0.0%      -      -      -      -    824   4127   1054   796   44.6       -  
browser-rapid-webgpu-swiftshader historical browser               -    -   4      3  0.0%      -      -      -      -  63861  73484   4507   384   57.9       -  
browser-tesseract-wasm-auto-chro historical browser               -    -   4    237  0.0%      -      -      -      -    556   4265    819   380    6.7       -  
browser-unkernel-chromium160-rap historical browser               -    1   1      1  0.0%      -      -      -      -  32311  32311 243151   557      -       -  
browser-unkernel-node-rapid-v6sm historical browser               -    1   1      0     -      -      -      -      -      -      -      -     -      -       -  
seed-web-2026-12-13-rapidocr     historical local-process         -    -   -     45  0.0%  53.8%  53.8%   0.0% 100.0%    725    993      -     -      -       -  web 53.8%
synth-cloud-default-doctr        historical local-process         -    -   -      8  0.0%      -      -      -      -    477    492      -     -      -       -  
synth-cloud-default-easyocr      historical local-process         -    -   -      8  0.0%      -      -      -      -   3980   4468      -     -      -       -  
synth-cloud-default-paddleocr    historical local-process         -    -   -      8  0.0%      -      -      -      -   1857   2135      -     -      -       -  
synth-cloud-default-rapidocr     historical local-process         -    -   -      8  0.0%      -      -      -      -    626    682      -     -      -       -  
synth-cloud-default-tesseract    historical local-process         -    -   -      8  0.0%      -      -      -      -    500    522      -     -      -       -  
synth-cloud-fast-doctr           historical local-process         -    -   -      8  0.0%      -      -      -      -    658    788      -     -      -       -  
synth-cloud-fast-easyocr         historical local-process         -    -   -      8  0.0%      -      -      -      -   1400   1495      -     -      -       -  
synth-cloud-fast-paddleocr       historical local-process         -    -   -      8  0.0%      -      -      -      -    309    408      -     -      -       -  
synth-cloud-fast-rapidocr        historical local-process         -    -   -      8  0.0%      -      -      -      -    322    364      -     -      -       -  
synth-cloud-fast-tesseract       historical local-process         -    -   -      8  0.0%      -      -      -      -    519    540      -     -      -       -  
userpc-2026-12-13-doctr          historical user-pc               -    -   -    307  0.0%  20.9%  31.9%   1.1%  97.8%   1429   2266      -     -      -       -  web 20.9%
userpc-2026-12-13-easyocr        historical user-pc               -    -   -    307  0.0%  16.5%  35.2%   0.0%  98.9%   2129  10490      -     -      -       -  web 16.5%
userpc-2026-12-13-paddleocr      historical user-pc               -    -   -    307  0.0%  71.4%  83.5%   0.0%  83.5%   3501  15614      -     -      -       -  web 71.4%
userpc-2026-12-13-rapidocr       historical user-pc               -    -   -    307  0.0%  61.5%  70.3%   0.0%  91.2%    550   1692      -     -      -       -  web 61.5%
userpc-2026-12-13-tesseract      historical user-pc               -    -   -    307  0.0%   6.6%   7.7%   0.0% 100.0%    219    571      -     -      -       -  web 6.6%
(rates on labelled photos of the test split; cpu = CPU limit, vis = visible cores; p50/p95/init in ms (warm handler time; init = median cold start); rss and pkg in MB)

Memory-size curve (each Lambda run; cost per 1,000 photos from warm billed time)
pipeline                               mem   cpu    p50    p95    max   init   rss  exact  $/1000  run
easyocr-1.7.2 (lambda/handler.py)     2048  1.16   3746  22871  27197   4342  2173  20.5%  0.3279  standin-fc-easyocr-2048
easyocr-1.7.2 (lambda/handler.py)     2560  1.45   2844  17185  22218   4234  2683  19.9%  0.3097  standin-fc-easyocr-2560
easyocr-1.7.2 (lambda/handler.py)     3008  1.70   2389  14325  17853   4186  3022  20.5%  0.3088  standin-fc-easyocr-3008
easyocr-1.7.2 (lambda/handler.py)     4096  2.31   1994  11560  15265   3946  3556  20.5%  0.3315  standin-fc-easyocr-4096
http-service (apigw)                  3008  1.70    922   2982   7775    720  1226  35.9%  0.0578  bench-api-default
onnxtr-0.10.0 (lambda/handler.py)     1536  0.87   2783   4872   8437   4420  1608  23.1%  0.0771  standin-fc-doctr-1536
onnxtr-0.10.0 (lambda/handler.py)     2048  1.16   3037   5538  11976   4470  1928  23.1%  0.1147  standin-fc-doctr-2048
onnxtr-0.10.0 (lambda/handler.py)     3008  1.70   1592   3277   8455   2934  2380  23.1%  0.0902  standin-fc-doctr-3008
onnxtr-0.10.0 (lambda/handler.py)     4096  2.31   1231   2559   6460   2567  2375  23.1%  0.0967  standin-fc-doctr-4096
paddleocr-3.8.0 (lambda/handler.py)   2048  1.16   2855  14768  36440   3910  2277  56.4%  0.1761  standin-fc-paddle-2048
paddleocr-3.8.0 (lambda/handler.py)   2560  1.45   2045  10226  28058   3250  2733  57.7%  0.1596  standin-fc-paddle-2560
paddleocr-3.8.0 (lambda/handler.py)   3008  1.70   1685   8343  19308   2846  2799  57.7%  0.1528  standin-fc-paddle-3008
paddleocr-3.8.0 (lambda/handler.py)   4096  2.31   2303  10114  24336   3341  2733  57.7%  0.2500  standin-fc-paddle-4096
pc-reader ocr_vin.py (rapidocr 3.10.   512  0.29  19287  45596  88587   2091   573  69.2%  0.1857  standin-fc-pc-reader-512
pc-reader ocr_vin.py (rapidocr 3.10.  2048  1.16   5103  12092  27961    933  1385  70.5%  0.1958  standin-fc-pc-reader-2048
pc-reader ocr_vin.py (rapidocr 3.10.  3008  1.70   3149   7276  16929    861  1239  70.5%  0.1760  standin-fc-pc-reader-3008
pc-reader ocr_vin.py (rapidocr 3.10.  4096  2.31   2254   5717  12634    844  1374  70.5%  0.1807  standin-fc-pc-reader-4096
rapidocr-3.10.1 (lambda/handler.py)    768  0.43  11458  30331  72255  24526   828  51.3%  0.1697  standin-fc-rapid-768
rapidocr-3.10.1 (lambda/handler.py)   2048  1.16   4261  11394  20485   9324  2060  51.9%  0.1653  standin-fc-rapid-2048
rapidocr-3.10.1 (lambda/handler.py)   3008  1.70   2862   7251  20212   5954  2412  51.9%  0.1570  standin-fc-rapid-3008
rapidocr-3.10.1 (lambda/handler.py)   4096  2.31   1883   6073  13613   4984  2188  51.9%  0.1689  standin-fc-rapid-4096
rapidocr-3.10.1 PP-OCRv4 (lambda/han   640  0.36  12580  40752 124750  26283   703  53.2%  0.1602  standin-fc-rapid-v4-640
rapidocr-3.10.1 PP-OCRv4 (lambda/han  2048  1.16   3543  11129  32477   7399  2041  53.2%  0.1503  standin-fc-rapid-v4-2048
rapidocr-3.10.1 PP-OCRv4 (lambda/han  3008  1.70   2181   7548  20013   5405  3050  53.2%  0.1416  standin-fc-rapid-v4-3008
rapidocr-3.10.1 PP-OCRv4 (lambda/han  4096  2.31   1446   4951  15094   4404  2853  53.2%  0.1301  standin-fc-rapid-v4-4096
tesseract-5.5.5 (lambda/handler.py)    192  0.11   3894  14342  28183   3914   160  14.1%  0.0182  standin-fc-tesseract-192
tesseract-5.5.5 (lambda/handler.py)   2048  1.16    399   1636   3884    779   161  14.1%  0.0211  standin-fc-tesseract-2048
tesseract-5.5.5 (lambda/handler.py)   3008  1.70    358   1391   2884    726   160  14.1%  0.0285  standin-fc-tesseract-3008
tesseract-5.5.5 (lambda/handler.py)   4096  2.31    405   1538   3216    725   162  14.1%  0.0418  standin-fc-tesseract-4096
vinread-rs 7cfa5350: Rust handler (e   128  0.07   6063  13861  18945   1424    97  67.9%  0.0150  standin-fc-cand-7cfa5350-128
vinread-rs 7cfa5350: Rust handler (e   192  0.11   4265  12561  17469   1020    98  67.3%  0.0183  standin-fc-cand-7cfa5350-192
vinread-rs 7cfa5350: Rust handler (e   256  0.14   2203   3741   5668   1392   122  68.6%  0.0098  standin-fc-cand-7cfa5350-256
vinread-rs 7cfa5350: Rust handler (e   320  0.18   1733   2981   6411   1341   127  68.6%  0.0097  standin-fc-cand-7cfa5350-320
vinread-rs 7cfa5350: Rust handler (e   384  0.22   1437   2670   5451    987   126  68.6%  0.0098  standin-fc-cand-7cfa5350-384
vinread-rs 7cfa5350: Rust handler (e   512  0.29   1259   3862   6748    886   129  69.2%  0.0146  standin-fc-cand-7cfa5350-512
vinread-rs 7cfa5350: Rust handler (e   640  0.36    968   3947   5299    748   129  69.9%  0.0180  standin-fc-cand-7cfa5350-640
vinread-rs 7cfa5350: Rust handler (e   768  0.43    784   3784   6043    709   132  71.2%  0.0195  standin-fc-cand-7cfa5350-768
vinread-rs 7cfa5350: Rust handler (e  1024  0.58    711   3736   6296    568   132  69.9%  0.0243  standin-fc-cand-7cfa5350-1024
vinread-rs 7cfa5350: Rust handler (e  1536  0.87    447   3012   5192    490   129  69.9%  0.0273  standin-fc-cand-7cfa5350-1536
vinread-rs 7cfa5350: Rust handler (e  1769  1.00    396   2384   3606    512   133  69.9%  0.0249  standin-fc-cand-7cfa5350-1769
vinread-rs 7cfa5350: Rust handler (e  2048  1.16    386   2223   3237    490   133  69.9%  0.0273  standin-fc-cand-7cfa5350-2048
vinread-rs 7cfa5350: Rust handler (e  3008  1.70    342   1825   3481    470   165  69.9%  0.0330  standin-fc-cand-7cfa5350-3008
vinread-rs 7cfa5350: Rust handler (e  4096  2.31    344   1923   3519    559   166  69.9%  0.0471  standin-fc-cand-7cfa5350-4096

Candidate: standin-fc-cand-7cfa5350-768 (no candidate passes BEAT-ALL yet; showing the closest)
Baselines: bench-api-default, standin-fc-doctr-1536, standin-fc-doctr-2048, standin-fc-doctr-3008, standin-fc-doctr-4096, standin-fc-easyocr-2048, standin-fc-easyocr-2560, standin-fc-easyocr-3008, standin-fc-easyocr-4096, standin-fc-paddle-2048, standin-fc-paddle-2560, standin-fc-paddle-3008, standin-fc-paddle-4096, standin-fc-pc-reader-2048, standin-fc-pc-reader-3008, standin-fc-pc-reader-4096, standin-fc-pc-reader-512, standin-fc-rapid-2048, standin-fc-rapid-3008, standin-fc-rapid-4096, standin-fc-rapid-768, standin-fc-rapid-v4-2048, standin-fc-rapid-v4-3008, standin-fc-rapid-v4-4096, standin-fc-rapid-v4-640, standin-fc-tesseract-192, standin-fc-tesseract-2048, standin-fc-tesseract-3008, standin-fc-tesseract-4096

FAIL  [SETUP] photo set complete: inspection 0, web 0 photos (expected at least inspection 177, web 45: unpack vin-ocr-bench-inspection.zip into the same folder?)
PASS  [SETUP] frozen test split: 156 test photos in measurements/labels/split.csv
PASS  [SETUP] every test photo labelled: 0 of 156 test photos have no label
PASS  [SETUP] ground truth size: 516 labelled photos (need 200)
DEFERRED  [SETUP] every label checked by 2 people: 516 of 516 labels name fewer than 2 people in checked_by (e.g. inspection/insp_a69559c3e39b.jpg); deferred by the author on 2026-12-13: blind model drafts (two medium, a high tie-break, and a high check where earlier labels differ) stand until the author and the specification verify every label
PASS  [SETUP] baseline present: reference OCR service API: bench-api-default
PASS  [SETUP] baseline present: RapidOCR with PP-OCRv4 models (the reference baseline reader) as a Lambda in the stand-in: standin-fc-rapid-v4-2048, standin-fc-rapid-v4-3008, standin-fc-rapid-v4-4096, standin-fc-rapid-v4-640
PASS  [SETUP] baseline present: RapidOCR with its current default models as a Lambda in the stand-in: standin-fc-rapid-2048, standin-fc-rapid-3008, standin-fc-rapid-4096, standin-fc-rapid-768
PASS  [SETUP] baseline present: PaddleOCR as a Lambda in the stand-in: standin-fc-paddle-2048, standin-fc-paddle-2560, standin-fc-paddle-3008, standin-fc-paddle-4096
PASS  [SETUP] baseline present: docTR as a Lambda in the stand-in: standin-fc-doctr-1536, standin-fc-doctr-2048, standin-fc-doctr-3008, standin-fc-doctr-4096
PASS  [SETUP] baseline present: EasyOCR as a Lambda in the stand-in: standin-fc-easyocr-2048, standin-fc-easyocr-2560, standin-fc-easyocr-3008, standin-fc-easyocr-4096
PASS  [SETUP] baseline present: Tesseract as a Lambda in the stand-in: standin-fc-tesseract-192, standin-fc-tesseract-2048, standin-fc-tesseract-3008, standin-fc-tesseract-4096
PASS  [SETUP] baseline present: the earlier reader (prior/pc-reader, its own Lambda image) in the stand-in: standin-fc-pc-reader-2048, standin-fc-pc-reader-3008, standin-fc-pc-reader-4096, standin-fc-pc-reader-512
PASS  [BEAT-ALL] exact vs bench-api-default: 71.2% vs 35.9% on 156 photos; wins 57, losses 2, McNemar one-sided p=3.07e-15
PASS  [BEAT-ALL] confidently wrong vs bench-api-default: 0.6% vs 19.2%
PASS  [BEAT-ALL] within one edit vs bench-api-default: 80.1% vs 40.4%
PASS  [BEAT-ALL] error rate vs bench-api-default: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs bench-api-default: difference -135 ms, 95% CI [-237, -30] on 516 photos
FAIL  [BEAT-ALL] handler_p95_ms vs bench-api-default: difference +820 ms, 95% CI [+355, +1273] on 516 photos
PASS  [BEAT-ALL] init_ms vs bench-api-default: 709.305 ms vs 720.000 ms
PASS  [BEAT-ALL] max_rss_mb vs bench-api-default: 132 MB vs 1226 MB
PASS  [BEAT-ALL] cost_per_1000 vs bench-api-default: 0.020 $ vs 0.058 $
PASS  [BEAT-ALL] exact vs standin-fc-doctr-1536: 71.2% vs 23.1% on 156 photos; wins 76, losses 1, McNemar one-sided p=5.16e-22
FAIL  [BEAT-ALL] confidently wrong vs standin-fc-doctr-1536: 0.6% vs 0.6%
PASS  [BEAT-ALL] within one edit vs standin-fc-doctr-1536: 80.1% vs 29.5%
PASS  [BEAT-ALL] error rate vs standin-fc-doctr-1536: 0.0% vs 3.2%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-doctr-1536: difference -2008 ms, 95% CI [-2076, -1876] on 501 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-doctr-1536: difference -1087 ms, 95% CI [-1379, -645] on 501 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-doctr-1536: 709.305 ms vs 4419.940 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-doctr-1536: 132 MB vs 1608 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-doctr-1536: 427.200 MB vs 1632.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-doctr-1536: 0.020 $ vs 0.077 $
PASS  [BEAT-ALL] exact vs standin-fc-doctr-2048: 71.2% vs 23.1% on 156 photos; wins 76, losses 1, McNemar one-sided p=5.16e-22
PASS  [BEAT-ALL] confidently wrong vs standin-fc-doctr-2048: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-doctr-2048: 80.1% vs 29.5%
PASS  [BEAT-ALL] error rate vs standin-fc-doctr-2048: 0.0% vs 0.2%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-doctr-2048: difference -2253 ms, 95% CI [-2373, -2111] on 515 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-doctr-2048: difference -1754 ms, 95% CI [-2464, -1305] on 515 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-doctr-2048: 709.305 ms vs 4469.670 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-doctr-2048: 132 MB vs 1928 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-doctr-2048: 427.200 MB vs 1632.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-doctr-2048: 0.020 $ vs 0.115 $
PASS  [BEAT-ALL] exact vs standin-fc-doctr-3008: 71.2% vs 23.1% on 156 photos; wins 76, losses 1, McNemar one-sided p=5.16e-22
PASS  [BEAT-ALL] confidently wrong vs standin-fc-doctr-3008: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-doctr-3008: 80.1% vs 29.5%
PASS  [BEAT-ALL] error rate vs standin-fc-doctr-3008: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-doctr-3008: difference -807 ms, 95% CI [-856, -681] on 516 photos
FAIL  [BEAT-ALL] handler_p95_ms vs standin-fc-doctr-3008: difference +507 ms, 95% CI [-141, +904] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-doctr-3008: 709.305 ms vs 2933.810 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-doctr-3008: 132 MB vs 2380 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-doctr-3008: 427.200 MB vs 1632.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-doctr-3008: 0.020 $ vs 0.090 $
PASS  [BEAT-ALL] exact vs standin-fc-doctr-4096: 71.2% vs 23.1% on 156 photos; wins 76, losses 1, McNemar one-sided p=5.16e-22
PASS  [BEAT-ALL] confidently wrong vs standin-fc-doctr-4096: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-doctr-4096: 80.1% vs 29.5%
PASS  [BEAT-ALL] error rate vs standin-fc-doctr-4096: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-doctr-4096: difference -446 ms, 95% CI [-492, -318] on 516 photos
FAIL  [BEAT-ALL] handler_p95_ms vs standin-fc-doctr-4096: difference +1225 ms, 95% CI [+779, +1494] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-doctr-4096: 709.305 ms vs 2567.310 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-doctr-4096: 132 MB vs 2375 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-doctr-4096: 427.200 MB vs 1632.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-doctr-4096: 0.020 $ vs 0.097 $
PASS  [BEAT-ALL] exact vs standin-fc-easyocr-2048: 71.2% vs 20.5% on 156 photos; wins 80, losses 1, McNemar one-sided p=3.39e-23
FAIL  [BEAT-ALL] confidently wrong vs standin-fc-easyocr-2048: 0.6% vs 0.6%
PASS  [BEAT-ALL] within one edit vs standin-fc-easyocr-2048: 80.1% vs 31.4%
PASS  [BEAT-ALL] error rate vs standin-fc-easyocr-2048: 0.0% vs 2.1%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-easyocr-2048: difference -2968 ms, 95% CI [-3233, -2794] on 505 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-easyocr-2048: difference -19114 ms, 95% CI [-19804, -18583] on 505 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-easyocr-2048: 709.305 ms vs 4342.110 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-easyocr-2048: 132 MB vs 2173 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-easyocr-2048: 427.200 MB vs 2697.500 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-easyocr-2048: 0.020 $ vs 0.328 $
PASS  [BEAT-ALL] exact vs standin-fc-easyocr-2560: 71.2% vs 19.9% on 156 photos; wins 81, losses 1, McNemar one-sided p=1.72e-23
PASS  [BEAT-ALL] confidently wrong vs standin-fc-easyocr-2560: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-easyocr-2560: 80.1% vs 30.8%
PASS  [BEAT-ALL] error rate vs standin-fc-easyocr-2560: 0.0% vs 0.6%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-easyocr-2560: difference -2059 ms, 95% CI [-2253, -1925] on 513 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-easyocr-2560: difference -13401 ms, 95% CI [-13870, -12759] on 513 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-easyocr-2560: 709.305 ms vs 4234.150 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-easyocr-2560: 132 MB vs 2683 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-easyocr-2560: 427.200 MB vs 2697.500 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-easyocr-2560: 0.020 $ vs 0.310 $
PASS  [BEAT-ALL] exact vs standin-fc-easyocr-3008: 71.2% vs 20.5% on 156 photos; wins 80, losses 1, McNemar one-sided p=3.39e-23
PASS  [BEAT-ALL] confidently wrong vs standin-fc-easyocr-3008: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-easyocr-3008: 80.1% vs 31.4%
PASS  [BEAT-ALL] error rate vs standin-fc-easyocr-3008: 0.0% vs 0.2%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-easyocr-3008: difference -1605 ms, 95% CI [-1957, -1485] on 515 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-easyocr-3008: difference -10541 ms, 95% CI [-11042, -10069] on 515 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-easyocr-3008: 709.305 ms vs 4186.030 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-easyocr-3008: 132 MB vs 3022 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-easyocr-3008: 427.200 MB vs 2697.500 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-easyocr-3008: 0.020 $ vs 0.309 $
PASS  [BEAT-ALL] exact vs standin-fc-easyocr-4096: 71.2% vs 20.5% on 156 photos; wins 80, losses 1, McNemar one-sided p=3.39e-23
PASS  [BEAT-ALL] confidently wrong vs standin-fc-easyocr-4096: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-easyocr-4096: 80.1% vs 31.4%
PASS  [BEAT-ALL] error rate vs standin-fc-easyocr-4096: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-easyocr-4096: difference -1210 ms, 95% CI [-1632, -1076] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-easyocr-4096: difference -7776 ms, 95% CI [-8301, -7310] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-easyocr-4096: 709.305 ms vs 3945.705 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-easyocr-4096: 132 MB vs 3556 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-easyocr-4096: 427.200 MB vs 2697.500 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-easyocr-4096: 0.020 $ vs 0.331 $
PASS  [BEAT-ALL] exact vs standin-fc-paddle-2048: 71.2% vs 56.4% on 156 photos; wins 29, losses 6, McNemar one-sided p=5.84e-05
PASS  [BEAT-ALL] confidently wrong vs standin-fc-paddle-2048: 0.6% vs 1.9%
PASS  [BEAT-ALL] within one edit vs standin-fc-paddle-2048: 80.1% vs 63.5%
PASS  [BEAT-ALL] error rate vs standin-fc-paddle-2048: 0.0% vs 3.6%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-paddle-2048: difference -2077 ms, 95% CI [-3037, -1608] on 497 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-paddle-2048: difference -10983 ms, 95% CI [-12876, -9041] on 497 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-paddle-2048: 709.305 ms vs 3909.820 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-paddle-2048: 132 MB vs 2277 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-paddle-2048: 427.200 MB vs 2781.900 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-paddle-2048: 0.020 $ vs 0.176 $
PASS  [BEAT-ALL] exact vs standin-fc-paddle-2560: 71.2% vs 57.7% on 156 photos; wins 27, losses 6, McNemar one-sided p=0.000162
PASS  [BEAT-ALL] confidently wrong vs standin-fc-paddle-2560: 0.6% vs 2.6%
PASS  [BEAT-ALL] within one edit vs standin-fc-paddle-2560: 80.1% vs 64.7%
PASS  [BEAT-ALL] error rate vs standin-fc-paddle-2560: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-paddle-2560: difference -1260 ms, 95% CI [-2425, -942] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-paddle-2560: difference -6442 ms, 95% CI [-7584, -5430] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-paddle-2560: 709.305 ms vs 3249.720 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-paddle-2560: 132 MB vs 2733 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-paddle-2560: 427.200 MB vs 2781.900 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-paddle-2560: 0.020 $ vs 0.160 $
PASS  [BEAT-ALL] exact vs standin-fc-paddle-3008: 71.2% vs 57.7% on 156 photos; wins 27, losses 6, McNemar one-sided p=0.000162
PASS  [BEAT-ALL] confidently wrong vs standin-fc-paddle-3008: 0.6% vs 2.6%
PASS  [BEAT-ALL] within one edit vs standin-fc-paddle-3008: 80.1% vs 64.7%
PASS  [BEAT-ALL] error rate vs standin-fc-paddle-3008: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-paddle-3008: difference -901 ms, 95% CI [-1804, -648] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-paddle-3008: difference -4559 ms, 95% CI [-5675, -3917] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-paddle-3008: 709.305 ms vs 2846.370 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-paddle-3008: 132 MB vs 2799 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-paddle-3008: 427.200 MB vs 2781.900 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-paddle-3008: 0.020 $ vs 0.153 $
PASS  [BEAT-ALL] exact vs standin-fc-paddle-4096: 71.2% vs 57.7% on 156 photos; wins 27, losses 6, McNemar one-sided p=0.000162
PASS  [BEAT-ALL] confidently wrong vs standin-fc-paddle-4096: 0.6% vs 2.6%
PASS  [BEAT-ALL] within one edit vs standin-fc-paddle-4096: 80.1% vs 64.7%
PASS  [BEAT-ALL] error rate vs standin-fc-paddle-4096: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-paddle-4096: difference -1519 ms, 95% CI [-2299, -1031] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-paddle-4096: difference -6330 ms, 95% CI [-7833, -5370] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-paddle-4096: 709.305 ms vs 3341.010 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-paddle-4096: 132 MB vs 2733 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-paddle-4096: 427.200 MB vs 2781.900 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-paddle-4096: 0.020 $ vs 0.250 $
PASS  [BEAT-ALL] exact vs standin-fc-pc-reader-2048: 71.2% vs 70.5% on 156 photos; wins 10, losses 9, McNemar one-sided p=0.5
PASS  [BEAT-ALL] confidently wrong vs standin-fc-pc-reader-2048: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-pc-reader-2048: 80.1% vs 78.8%
PASS  [BEAT-ALL] error rate vs standin-fc-pc-reader-2048: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-pc-reader-2048: difference -4319 ms, 95% CI [-4531, -4042] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-pc-reader-2048: difference -8308 ms, 95% CI [-10132, -7249] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-pc-reader-2048: 709.305 ms vs 933.150 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-pc-reader-2048: 132 MB vs 1385 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-pc-reader-2048: 427.200 MB vs 1268.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-pc-reader-2048: 0.020 $ vs 0.196 $
PASS  [BEAT-ALL] exact vs standin-fc-pc-reader-3008: 71.2% vs 70.5% on 156 photos; wins 10, losses 9, McNemar one-sided p=0.5
PASS  [BEAT-ALL] confidently wrong vs standin-fc-pc-reader-3008: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-pc-reader-3008: 80.1% vs 78.8%
PASS  [BEAT-ALL] error rate vs standin-fc-pc-reader-3008: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-pc-reader-3008: difference -2365 ms, 95% CI [-2457, -2170] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-pc-reader-3008: difference -3492 ms, 95% CI [-4715, -2941] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-pc-reader-3008: 709.305 ms vs 860.725 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-pc-reader-3008: 132 MB vs 1239 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-pc-reader-3008: 427.200 MB vs 1268.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-pc-reader-3008: 0.020 $ vs 0.176 $
PASS  [BEAT-ALL] exact vs standin-fc-pc-reader-4096: 71.2% vs 70.5% on 156 photos; wins 10, losses 9, McNemar one-sided p=0.5
PASS  [BEAT-ALL] confidently wrong vs standin-fc-pc-reader-4096: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-pc-reader-4096: 80.1% vs 78.8%
PASS  [BEAT-ALL] error rate vs standin-fc-pc-reader-4096: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-pc-reader-4096: difference -1469 ms, 95% CI [-1610, -1378] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-pc-reader-4096: difference -1933 ms, 95% CI [-2382, -1290] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-pc-reader-4096: 709.305 ms vs 843.965 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-pc-reader-4096: 132 MB vs 1374 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-pc-reader-4096: 427.200 MB vs 1268.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-pc-reader-4096: 0.020 $ vs 0.181 $
PASS  [BEAT-ALL] exact vs standin-fc-pc-reader-512: 71.2% vs 69.2% on 156 photos; wins 12, losses 9, McNemar one-sided p=0.332
FAIL  [BEAT-ALL] confidently wrong vs standin-fc-pc-reader-512: 0.6% vs 0.6%
PASS  [BEAT-ALL] within one edit vs standin-fc-pc-reader-512: 80.1% vs 77.6%
PASS  [BEAT-ALL] error rate vs standin-fc-pc-reader-512: 0.0% vs 3.9%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-pc-reader-512: difference -18516 ms, 95% CI [-19514, -17732] on 498 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-pc-reader-512: difference -41839 ms, 95% CI [-48268, -37882] on 498 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-pc-reader-512: 709.305 ms vs 2091.010 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-pc-reader-512: 132 MB vs 573 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-pc-reader-512: 427.200 MB vs 1268.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-pc-reader-512: 0.020 $ vs 0.186 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-2048: 71.2% vs 51.9% on 156 photos; wins 33, losses 3, McNemar one-sided p=1.14e-07
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-2048: 0.6% vs 1.9%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-2048: 80.1% vs 57.1%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-2048: 0.0% vs 0.2%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-2048: difference -3476 ms, 95% CI [-3998, -3059] on 515 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-2048: difference -7610 ms, 95% CI [-8438, -6051] on 515 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-2048: 709.305 ms vs 9323.510 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-2048: 132 MB vs 2060 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-2048: 427.200 MB vs 1254.200 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-2048: 0.020 $ vs 0.165 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-3008: 71.2% vs 51.9% on 156 photos; wins 33, losses 3, McNemar one-sided p=1.14e-07
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-3008: 0.6% vs 1.9%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-3008: 80.1% vs 57.1%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-3008: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-3008: difference -2077 ms, 95% CI [-2304, -1764] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-3008: difference -3467 ms, 95% CI [-4119, -2477] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-3008: 709.305 ms vs 5953.685 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-3008: 132 MB vs 2412 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-3008: 427.200 MB vs 1254.200 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-3008: 0.020 $ vs 0.157 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-4096: 71.2% vs 51.9% on 156 photos; wins 33, losses 3, McNemar one-sided p=1.14e-07
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-4096: 0.6% vs 1.9%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-4096: 80.1% vs 57.1%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-4096: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-4096: difference -1098 ms, 95% CI [-1394, -903] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-4096: difference -2289 ms, 95% CI [-3174, -1315] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-4096: 709.305 ms vs 4984.080 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-4096: 132 MB vs 2188 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-4096: 427.200 MB vs 1254.200 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-4096: 0.020 $ vs 0.169 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-768: 71.2% vs 51.3% on 156 photos; wins 34, losses 3, McNemar one-sided p=6.17e-08
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-768: 0.6% vs 1.9%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-768: 80.1% vs 56.4%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-768: 0.0% vs 0.8%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-768: difference -10673 ms, 95% CI [-12188, -9595] on 512 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-768: difference -26547 ms, 95% CI [-30364, -23187] on 512 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-768: 709.305 ms vs 24525.595 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-768: 132 MB vs 828 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-768: 427.200 MB vs 1254.200 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-768: 0.020 $ vs 0.170 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-v4-2048: 71.2% vs 53.2% on 156 photos; wins 31, losses 3, McNemar one-sided p=3.83e-07
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-v4-2048: 0.6% vs 3.2%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-v4-2048: 80.1% vs 59.6%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-v4-2048: 0.0% vs 0.2%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-v4-2048: difference -2759 ms, 95% CI [-3066, -2488] on 515 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-v4-2048: difference -7345 ms, 95% CI [-9824, -6148] on 515 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-v4-2048: 709.305 ms vs 7399.150 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-v4-2048: 132 MB vs 2041 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-v4-2048: 427.200 MB vs 1282.800 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-v4-2048: 0.020 $ vs 0.150 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-v4-3008: 71.2% vs 53.2% on 156 photos; wins 31, losses 3, McNemar one-sided p=3.83e-07
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-v4-3008: 0.6% vs 3.2%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-v4-3008: 80.1% vs 59.6%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-v4-3008: 0.0% vs 0.2%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-v4-3008: difference -1396 ms, 95% CI [-1546, -1259] on 515 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-v4-3008: difference -3764 ms, 95% CI [-4797, -2893] on 515 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-v4-3008: 709.305 ms vs 5405.010 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-v4-3008: 132 MB vs 3050 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-v4-3008: 427.200 MB vs 1282.800 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-v4-3008: 0.020 $ vs 0.142 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-v4-4096: 71.2% vs 53.2% on 156 photos; wins 31, losses 3, McNemar one-sided p=3.83e-07
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-v4-4096: 0.6% vs 3.2%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-v4-4096: 80.1% vs 59.6%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-v4-4096: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-v4-4096: difference -662 ms, 95% CI [-765, -526] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-v4-4096: difference -1167 ms, 95% CI [-1857, -717] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-v4-4096: 709.305 ms vs 4403.880 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-v4-4096: 132 MB vs 2853 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-v4-4096: 427.200 MB vs 1282.800 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-v4-4096: 0.020 $ vs 0.130 $
PASS  [BEAT-ALL] exact vs standin-fc-rapid-v4-640: 71.2% vs 53.2% on 156 photos; wins 31, losses 3, McNemar one-sided p=3.83e-07
PASS  [BEAT-ALL] confidently wrong vs standin-fc-rapid-v4-640: 0.6% vs 1.3%
PASS  [BEAT-ALL] within one edit vs standin-fc-rapid-v4-640: 80.1% vs 59.6%
PASS  [BEAT-ALL] error rate vs standin-fc-rapid-v4-640: 0.0% vs 4.4%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-rapid-v4-640: difference -11804 ms, 95% CI [-12687, -10832] on 492 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-rapid-v4-640: difference -36968 ms, 95% CI [-41696, -29988] on 492 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-rapid-v4-640: 709.305 ms vs 26282.650 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-rapid-v4-640: 132 MB vs 703 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-rapid-v4-640: 427.200 MB vs 1282.800 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-rapid-v4-640: 0.020 $ vs 0.160 $
PASS  [BEAT-ALL] exact vs standin-fc-tesseract-192: 71.2% vs 14.1% on 156 photos; wins 90, losses 1, McNemar one-sided p=3.72e-26
FAIL  [BEAT-ALL] confidently wrong vs standin-fc-tesseract-192: 0.6% vs 0.0%
PASS  [BEAT-ALL] within one edit vs standin-fc-tesseract-192: 80.1% vs 14.7%
PASS  [BEAT-ALL] error rate vs standin-fc-tesseract-192: 0.0% vs 0.0%
PASS  [BEAT-ALL] handler_p50_ms vs standin-fc-tesseract-192: difference -3110 ms, 95% CI [-3777, -2130] on 516 photos
PASS  [BEAT-ALL] handler_p95_ms vs standin-fc-tesseract-192: difference -10558 ms, 95% CI [-12260, -9104] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-tesseract-192: 709.305 ms vs 3913.750 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-tesseract-192: 132 MB vs 160 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-tesseract-192: 427.200 MB vs 1199.000 MB
FAIL  [BEAT-ALL] cost_per_1000 vs standin-fc-tesseract-192: 0.020 $ vs 0.018 $
PASS  [BEAT-ALL] exact vs standin-fc-tesseract-2048: 71.2% vs 14.1% on 156 photos; wins 90, losses 1, McNemar one-sided p=3.72e-26
FAIL  [BEAT-ALL] confidently wrong vs standin-fc-tesseract-2048: 0.6% vs 0.0%
PASS  [BEAT-ALL] within one edit vs standin-fc-tesseract-2048: 80.1% vs 14.7%
PASS  [BEAT-ALL] error rate vs standin-fc-tesseract-2048: 0.0% vs 0.0%
FAIL  [BEAT-ALL] handler_p50_ms vs standin-fc-tesseract-2048: difference +385 ms, 95% CI [+296, +505] on 516 photos
FAIL  [BEAT-ALL] handler_p95_ms vs standin-fc-tesseract-2048: difference +2148 ms, 95% CI [+1833, +2416] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-tesseract-2048: 709.305 ms vs 778.675 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-tesseract-2048: 132 MB vs 161 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-tesseract-2048: 427.200 MB vs 1199.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-tesseract-2048: 0.020 $ vs 0.021 $
PASS  [BEAT-ALL] exact vs standin-fc-tesseract-3008: 71.2% vs 14.1% on 156 photos; wins 90, losses 1, McNemar one-sided p=3.72e-26
FAIL  [BEAT-ALL] confidently wrong vs standin-fc-tesseract-3008: 0.6% vs 0.0%
PASS  [BEAT-ALL] within one edit vs standin-fc-tesseract-3008: 80.1% vs 14.7%
PASS  [BEAT-ALL] error rate vs standin-fc-tesseract-3008: 0.0% vs 0.0%
FAIL  [BEAT-ALL] handler_p50_ms vs standin-fc-tesseract-3008: difference +427 ms, 95% CI [+349, +527] on 516 photos
FAIL  [BEAT-ALL] handler_p95_ms vs standin-fc-tesseract-3008: difference +2393 ms, 95% CI [+2130, +2597] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-tesseract-3008: 709.305 ms vs 726.185 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-tesseract-3008: 132 MB vs 160 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-tesseract-3008: 427.200 MB vs 1199.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-tesseract-3008: 0.020 $ vs 0.028 $
PASS  [BEAT-ALL] exact vs standin-fc-tesseract-4096: 71.2% vs 14.1% on 156 photos; wins 90, losses 1, McNemar one-sided p=3.72e-26
FAIL  [BEAT-ALL] confidently wrong vs standin-fc-tesseract-4096: 0.6% vs 0.0%
PASS  [BEAT-ALL] within one edit vs standin-fc-tesseract-4096: 80.1% vs 14.7%
PASS  [BEAT-ALL] error rate vs standin-fc-tesseract-4096: 0.0% vs 0.0%
FAIL  [BEAT-ALL] handler_p50_ms vs standin-fc-tesseract-4096: difference +379 ms, 95% CI [+303, +496] on 516 photos
FAIL  [BEAT-ALL] handler_p95_ms vs standin-fc-tesseract-4096: difference +2246 ms, 95% CI [+1971, +2491] on 516 photos
PASS  [BEAT-ALL] init_ms vs standin-fc-tesseract-4096: 709.305 ms vs 725.305 ms
PASS  [BEAT-ALL] max_rss_mb vs standin-fc-tesseract-4096: 132 MB vs 162 MB
PASS  [BEAT-ALL] package_mb vs standin-fc-tesseract-4096: 427.200 MB vs 1199.000 MB
PASS  [BEAT-ALL] cost_per_1000 vs standin-fc-tesseract-4096: 0.020 $ vs 0.042 $
PASS  [BEAT-ALL] handler_p50_ms vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 2,048 MB: 784.450 vs 2600
PASS  [BEAT-ALL] handler_p95_ms vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 2,048 MB: 3783.990 vs 5100
PASS  [BEAT-ALL] max_rss_mb vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 2,048 MB: 132 vs 1260
PASS  [BEAT-ALL] cost_per_1000 vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 2,048 MB: 0.020 vs 0.1
PASS  [BEAT-ALL] init_ms vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 2,048 MB: 709.305 vs 9400
PASS  [BEAT-ALL] handler_p50_ms vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 3,008 MB: 784.450 vs 1900
FAIL  [BEAT-ALL] handler_p95_ms vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 3,008 MB: 3783.990 vs 3500
PASS  [BEAT-ALL] max_rss_mb vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 3,008 MB: 132 vs 1290
PASS  [BEAT-ALL] cost_per_1000 vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 3,008 MB: 0.020 vs 0.1
PASS  [BEAT-ALL] handler_p50_ms vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 4,096 MB: 784.450 vs 2100
PASS  [BEAT-ALL] handler_p95_ms vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 4,096 MB: 3783.990 vs 3800
PASS  [BEAT-ALL] max_rss_mb vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 4,096 MB: 132 vs 1210
PASS  [BEAT-ALL] cost_per_1000 vs reference: reference table: RapidOCR PP-OCRv4 container Lambda on real AWS, 4,096 MB: 0.020 vs 0.15
FAIL  [REQUIRED] specification's hard limits at 3,008 MB: every photo read: 0 of 0 photos of data/vin/inspection + web (standin-fc-cand-7cfa5350-3008)
PASS  [REQUIRED] specification's hard limits at 3,008 MB: errors: 0.0% (limit 0%)
PASS  [REQUIRED] specification's hard limits at 3,008 MB: handler_max_ms: 3481 ms (limit 5000 ms)
PASS  [REQUIRED] specification's hard limits at 3,008 MB: max_rss_mb: 165 MB (limit 3072 MB)
PASS  [REQUIRED] specification's hard limits at 3,008 MB: package_mb: 427 MB (limit 10240 MB)
PASS  [REQUIRED] specification's hard limits at 3,008 MB: output contract: 0 rows lack one of text, vin, kind, confidence, candidates, checksum_ok, orientation, status, reason or a status ok/retake/review
PASS  [REQUIRED] specification's hard limits at 3,008 MB: models baked in (ran offline): run.json offline = True (run the container with --network none)
PASS  [REQUIRED] specification's hard limits at 3,008 MB: cold starts measured: 10 cold starts with an init time (need 10)
PASS  [REQUIRED] specification's hard limits at 3,008 MB: deterministic: 0 of 10 repeated photos changed answer (need >= 5 repeated)
FAIL  [REQUIRED] specification's hard limits at 3,008 MB: exact >= best baseline: 69.9% vs 70.5%
FAIL  [REQUIRED] specification's hard limits at 3,008 MB: confidently wrong <= best baseline: 0.6% vs 0.0%
FAIL  [STRETCH] specification's limits even at <= 256 MB: every photo read: 0 of 0 photos of data/vin/inspection + web (standin-fc-cand-7cfa5350-128)
PASS  [STRETCH] specification's limits even at <= 256 MB: errors: 0.0% (limit 0%)
FAIL  [STRETCH] specification's limits even at <= 256 MB: handler_max_ms: 18945 ms (limit 5000 ms)
PASS  [STRETCH] specification's limits even at <= 256 MB: output contract: 0 rows lack one of text, vin, kind, confidence, candidates, checksum_ok, orientation, status, reason or a status ok/retake/review
PASS  [STRETCH] specification's limits even at <= 256 MB: models baked in (ran offline): run.json offline = True (run the container with --network none)
FAIL  [STRETCH] specification's limits even at <= 256 MB: exact >= best baseline: 67.9% vs 70.5%
PASS  [STRETCH] specification's limits even at <= 256 MB: confidently wrong <= best baseline: 0.0% vs 0.0%
FAIL  [STRETCH] works at Lambda's lowest spec (128 MB): every photo read: 0 of 0 photos of data/vin/inspection + web (standin-fc-cand-7cfa5350-128)
PASS  [STRETCH] works at Lambda's lowest spec (128 MB): errors: 0.0% (limit 0%)
PASS  [STRETCH] works at Lambda's lowest spec (128 MB): handler_max_ms: 18945 ms (limit 29000 ms)
PASS  [STRETCH] works at Lambda's lowest spec (128 MB): init_ms: 1424 ms (limit 10000 ms)
PASS  [STRETCH] works at Lambda's lowest spec (128 MB): output contract: 0 rows lack one of text, vin, kind, confidence, candidates, checksum_ok, orientation, status, reason or a status ok/retake/review
PASS  [STRETCH] works at Lambda's lowest spec (128 MB): models baked in (ran offline): run.json offline = True (run the container with --network none)
FAIL  [STRETCH] works at Lambda's lowest spec (128 MB): exact >= best baseline: 67.9% vs 70.5%
FAIL  [STRETCH] handler_p95_ms <= 0.5 x best baseline: 3783.990 vs limit 695.730
FAIL  [STRETCH] cost_per_1000 <= 0.5 x best baseline: 0.020 vs limit 0.009

1 check(s) DEFERRED by a decision of the author (docs/BENCHMARK.md)
NOT MET: 29 of 342 checks failed
```
