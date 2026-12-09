#include "ArrhythmiaDetector.h"
#include "scaler_params.h"
#include <math.h>

extern "C" { void score(double * input, double * output); }

static inline float ringAt(const float *buf, int size, long idx) {
    long m = idx % size;
    if (m < 0) m += size;
    return buf[m];
}

void ArrhythmiaDetector::begin(float samplingRateHz) {
    fs_ = samplingRateHz;
    // int() truncate -- SAMA seperti Python (QRS_HALF_WIN_SAMP = int(110*FS/1000.0)),
    // BUKAN round(). Di FS=100/200Hz (dipakai firmware) hasilnya kebetulan identik
    // (nilai genap), tapi truncate dipakai agar tetap 1:1 kalau FS lain dipakai suatu saat.
    qrsHalfWinSamp_ = (int)(110.0f * fs_ / 1000.0f);
    stOffsetSamp_   = (int)(80.0f  * fs_ / 1000.0f);
    if (qrsHalfWinSamp_ < 3) qrsHalfWinSamp_ = 3;
    if (stOffsetSamp_ < 1)   stOffsetSamp_ = 1;

    sampleCounter_ = 0;
    ringHead_ = 0;
    for (int i = 0; i < RING_SIZE; i++) ringBuf_[i] = 0.0f;

    pendingPeak_ = false;
    pendingPeakSampleIdx_ = 0;
    pendingRR_ = -1.0f;

    histHead_ = 0;
    histCount_ = 0;

    ppgHistHead_ = 0;
    ppgHistCount_ = 0;

    for (int i = 0; i < SMOOTH_SIZE; i++) smoothBuf_[i] = 0;
    smoothIdx_ = 0;
    smoothCount_ = 0;
    smoothedLabel_ = 0;

    everRan_ = false;
    lastProb_ = 0.0f;
    lastInferMs_ = 0;
    lastAttemptMs_ = 0;
}

void ArrhythmiaDetector::onPPGBeat(float ppMs) {
    // Beda dgn onRPeak() (yg ditunda ke finalizePendingPeak_() krn butuh sampel
    // pasca-R-peak utk morfologi): interval P-P tidak butuh finalisasi apa pun --
    // simpan langsung. Beat pertama tiap segmen (ppMs<=0, belum ada interval valid,
    // sejajar konvensi onRPeak() "if (rr>0.0f)") sengaja DIBUANG dari riwayat.
    if (ppMs > 0.0f) {
        PPGRecord &rec = ppgHist_[ppgHistHead_];
        rec.tMs = millis();
        rec.pp  = ppMs;
        ppgHistHead_ = (ppgHistHead_ + 1) % PPG_HIST_SIZE;
        if (ppgHistCount_ < PPG_HIST_SIZE) ppgHistCount_++;
    }
}

void ArrhythmiaDetector::onEcgSample(float acValue) {
    long idx = sampleCounter_;
    ringBuf_[idx % RING_SIZE] = acValue;
    sampleCounter_++;

    if (pendingPeak_ && idx >= pendingPeakSampleIdx_ + stOffsetSamp_) {
        finalizePendingPeak_();
    }
}

void ArrhythmiaDetector::onRPeak(float rrMs) {
    // Beat baru datang sebelum beat sebelumnya selesai difinalisasi (RR < offset ST,
    // praktis tidak terjadi secara fisiologis) -- buang yang lama drpd macet.
    pendingPeak_ = true;
    pendingPeakSampleIdx_ = sampleCounter_ - 1;
    pendingRR_ = rrMs;
    // Catatan waktu beat memakai millis() saat R-peak TERDETEKSI (bukan saat
    // difinalisasi ~ST_OFFSET_MS kemudian) supaya window waktu tetap akurat.
    // Disimpan lewat variabel sementara di finalizePendingPeak_.
}

void ArrhythmiaDetector::finalizePendingPeak_() {
    long peakIdx = pendingPeakSampleIdx_;
    float rr = pendingRR_;
    pendingPeak_ = false;

    long lo = peakIdx - qrsHalfWinSamp_;
    long hi = peakIdx + qrsHalfWinSamp_;
    if (lo < 0) return;   // belum cukup riwayat (persis spt Python: lo<0 -> None)

    int winLen = (int)(hi - lo + 1);
    if (winLen < 10) return;

    // Baseline = rata-rata 5 sampel pertama & 5 sampel terakhir jendela
    float sumFirst = 0.0f, sumLast = 0.0f;
    for (int i = 0; i < 5; i++) sumFirst += ringAt(ringBuf_, RING_SIZE, lo + i);
    for (int i = 0; i < 5; i++) sumLast  += ringAt(ringBuf_, RING_SIZE, hi - i);
    float baseline = (sumFirst / 5.0f + sumLast / 5.0f) / 2.0f;

    int center = qrsHalfWinSamp_;   // index (relatif ke lo) dari sampel R-peak
    int slo = center - 5; if (slo < 0) slo = 0;
    int shi = center + 6; if (shi > winLen) shi = winLen;   // eksklusif, spt Python

    int   peakLocal = slo;
    float peakDev = fabsf(ringAt(ringBuf_, RING_SIZE, lo + slo) - baseline);
    for (int i = slo + 1; i < shi; i++) {
        float d = fabsf(ringAt(ringBuf_, RING_SIZE, lo + i) - baseline);
        if (d > peakDev) { peakDev = d; peakLocal = i; }
    }
    if (peakDev < 1e-6f) return;   // amplitudo nol -- sinyal datar, buang (spt Python)

    float thr = 0.3f * peakDev;
    int left = peakLocal, right = peakLocal;
    while (left > 0 && fabsf(ringAt(ringBuf_, RING_SIZE, lo + left - 1) - baseline) > thr) left--;
    while (right < winLen - 1 && fabsf(ringAt(ringBuf_, RING_SIZE, lo + right + 1) - baseline) > thr) right++;
    float widthMs = (float)(right - left) * (1000.0f / fs_);

    // Konversi ADC count ke millivolt (mV) terkalibrasi:
    // ESP32 ADC: 3.3V (3300 mV) per 4095 count, Penguatan modul AD8232 G = 1100
    // V_ekg (mV) = adc_count * (3300.0 / (4095.0 * 1100.0)) = adc_count * 0.0007326 mV
    const float ADC_TO_MV = 3300.0f / (4095.0f * 1100.0f);

    float stLevel = (ringAt(ringBuf_, RING_SIZE, peakIdx + stOffsetSamp_) - baseline) * ADC_TO_MV;

    // Simpan beat (rr<=0 => beat pertama setelah leads-on, tidak punya RR valid -- dibuang)
    if (rr > 0.0f) {
        BeatRecord &rec = hist_[histHead_];
        rec.tMs   = millis();
        rec.rr    = rr;
        rec.amp   = peakDev * ADC_TO_MV;
        rec.width = widthMs;
        rec.st    = stLevel;
        histHead_ = (histHead_ + 1) % HIST_SIZE;
        if (histCount_ < HIST_SIZE) histCount_++;
    }
}

int ArrhythmiaDetector::countInWindow_(unsigned long nowMs) const {
    unsigned long cutoff = (nowMs > WINDOW_MS) ? (nowMs - WINDOW_MS) : 0;
    int n = 0;
    for (int i = 0; i < histCount_; i++) {
        if (hist_[i].tMs >= cutoff) n++;
    }
    return n;
}

void ArrhythmiaDetector::update(unsigned long nowMs) {
    // Irama STEP_MS diatur oleh lastAttemptMs_ (percobaan), BUKAN lastInferMs_:
    // lastInferMs_ cuma boleh maju kalau runInference_ benar-benar sukses (di
    // akhir fungsi itu), supaya window yg dilewati tidak tampak sbg window baru.
    if (lastAttemptMs_ == 0 || (nowMs - lastAttemptMs_) >= STEP_MS) {
        lastAttemptMs_ = nowMs;
        runInference_(nowMs);
    }
}

void ArrhythmiaDetector::runInference_(unsigned long nowMs) {
    unsigned long cutoff = (nowMs > WINDOW_MS) ? (nowMs - WINDOW_MS) : 0;

    static const int MAXN = HIST_SIZE;
    float rr[MAXN], amp[MAXN], width[MAXN], st[MAXN];
    int n = 0;

    // Riwayat bisa sudah "wrap" (histHead_ = slot penulisan tertua saat penuh) --
    // scan HARUS mulai dari beat TERTUA supaya rr[]/amp[]/... berurutan waktu.
    // rmssd/pnn50 pakai diff antar-elemen BERURUTAN, jadi urutan kronologis WAJIB benar.
    int startIdx = (histCount_ == HIST_SIZE) ? histHead_ : 0;
    for (int k = 0; k < histCount_ && n < MAXN; k++) {
        int i = (startIdx + k) % HIST_SIZE;
        if (hist_[i].tMs >= cutoff) {
            rr[n] = hist_[i].rr; amp[n] = hist_[i].amp;
            width[n] = hist_[i].width; st[n] = hist_[i].st;
            n++;
        }
    }

    // Setara MIN_BEATS=5 beat teranotasi di Python (>=4 nilai RR dlm jendela)
    if (n < 4) return;

    // ---- HRV timing (persis extract_features_from_rr) ----
    float sumRR = 0.0f;
    for (int i = 0; i < n; i++) sumRR += rr[i];
    float meanRR = sumRR / n;

    float sqDiffSum = 0.0f;
    for (int i = 0; i < n; i++) { float d = rr[i] - meanRR; sqDiffSum += d * d; }
    float sdnn = (n > 1) ? sqrtf(sqDiffSum / (n - 1)) : 0.0f;   // ddof=1

    int nDiff = n - 1;
    float rmssd = 0.0f, pnn50Count = 0.0f;
    if (nDiff > 0) {
        float sqSum = 0.0f;
        for (int i = 0; i < nDiff; i++) {
            float diff = rr[i + 1] - rr[i];
            sqSum += diff * diff;
            if (fabsf(diff) > 50.0f) pnn50Count += 1.0f;
        }
        rmssd = sqrtf(sqSum / nDiff);
    }
    float pnn50 = (nDiff > 0) ? (pnn50Count / nDiff) * 100.0f : 0.0f;
    float bpm = (meanRR > 0.0f) ? (60000.0f / meanRR) : 0.0f;

    float sd1 = rmssd / sqrtf(2.0f);
    float sd2sq = 2.0f * sdnn * sdnn - 0.5f * rmssd * rmssd;
    if (sd2sq < 0.01f) sd2sq = 0.01f;
    float sd2 = sqrtf(sd2sq);
    float sd1_sd2 = sd1 / (sd2 + 1e-6f);
    float relRmssd = rmssd / (sdnn + 1e-6f);
    float cvRR = sdnn / (meanRR + 1e-6f);

    // ---- Morfologi QRS/ST (rata2 & std POPULASI, ddof=0, persis np.std default) ----
    float sumAmp = 0, sumWidth = 0, sumSt = 0;
    for (int i = 0; i < n; i++) { sumAmp += amp[i]; sumWidth += width[i]; sumSt += st[i]; }
    float ampMean = sumAmp / n, widthMean = sumWidth / n, stMean = sumSt / n;

    float vAmp = 0, vWidth = 0, vSt = 0;
    for (int i = 0; i < n; i++) {
        float da = amp[i] - ampMean, dw = width[i] - widthMean, ds = st[i] - stMean;
        vAmp += da * da; vWidth += dw * dw; vSt += ds * ds;
    }
    float ampStd = sqrtf(vAmp / n), widthStd = sqrtf(vWidth / n), stStd = sqrtf(vSt / n);
    (void)bpm; (void)rmssd; (void)sd1; (void)sd2; (void)sd1_sd2; (void)pnn50; (void)relRmssd;
    (void)ampStd;   // dihitung tetap (paritas dgn 16-fitur penuh) tapi tdk dipakai di 8-fitur

    // ---- Riwayat interval P-P PPG dlm window yg SAMA (gather, sama pola dgn hist_) ----
    static const int MAXN_PPG = PPG_HIST_SIZE;
    float pp[MAXN_PPG];
    int nPpg = 0;
    int ppgStartIdx = (ppgHistCount_ == PPG_HIST_SIZE) ? ppgHistHead_ : 0;
    for (int k = 0; k < ppgHistCount_ && nPpg < MAXN_PPG; k++) {
        int i = (ppgStartIdx + k) % PPG_HIST_SIZE;
        if (ppgHist_[i].tMs >= cutoff) { pp[nPpg] = ppgHist_[i].pp; nPpg++; }
    }
    // Jika PPG tidak tersedia, isi fitur PPG dengan median training model.
    // RobustScaler mengubah median menjadi 0; ini memungkinkan inferensi ECG-only
    // tanpa menyuntikkan nilai PPG palsu. Jika PPG tersedia, gunakan hasil ukur.
    float bpmPpg = (float)SCALER_CENTER[6];
    float rmssdPpg = (float)SCALER_CENTER[7];
    if (nPpg >= 4) {
        float sumPp = 0.0f;
        for (int i = 0; i < nPpg; i++) sumPp += pp[i];
        float meanPp = sumPp / nPpg;
        bpmPpg = (meanPp > 0.0f) ? (60000.0f / meanPp) : bpmPpg;

        int nDiffPpg = nPpg - 1;
        if (nDiffPpg > 0) {
            float sqSumPpg = 0.0f;
            for (int i = 0; i < nDiffPpg; i++) {
                float diff = pp[i + 1] - pp[i];
                sqSumPpg += diff * diff;
            }
            rmssdPpg = sqrtf(sqSumPpg / nDiffPpg);
        }
    }

    // ---- Urutan WAJIB SAMA dgn komentar scaler_params.h (model ECG+PPG, 8 fitur seleksi) ----
    // [cv_rr, r_amp_mean, qrs_width_mean, qrs_width_std, st_level_mean, st_level_std,
    //  bpm_ppg, rmssd_ppg]
    double x[8] = {
        cvRR, ampMean, widthMean, widthStd, stMean, stStd, bpmPpg, rmssdPpg
    };
    for (int i = 0; i < 8; i++) lastRawFeatures_[i] = x[i];
    // Telemetri menandai PPG yang tidak cukup datanya sebagai 0; inferensi tetap
    // memakai median training di x[6..7] agar model dapat berjalan ECG-only.
    if (nPpg < 4) { lastRawFeatures_[6] = 0.0; lastRawFeatures_[7] = 0.0; }

    double xScaled[8];
    for (int i = 0; i < 8; i++) xScaled[i] = (x[i] - SCALER_CENTER[i]) / SCALER_SCALE[i];

    double output[2];
    score(xScaled, output);
    float prob = (float)output[1];
    int label = (prob >= DECISION_THRESHOLD) ? 1 : 0;

    smoothBuf_[smoothIdx_] = label;
    smoothIdx_ = (smoothIdx_ + 1) % SMOOTH_SIZE;
    if (smoothCount_ < SMOOTH_SIZE) smoothCount_++;

    int sum = 0;
    for (int i = 0; i < smoothCount_; i++) sum += smoothBuf_[i];
    smoothedLabel_ = (sum > smoothCount_ / 2) ? 1 : 0;

    everRan_ = true;
    lastProb_ = prob;
    lastInferMs_ = nowMs;   // HANYA di sini (inferensi sukses) -- lihat update()
}

void ArrhythmiaDetector::onLeadsOff() {
    pendingPeak_ = false;
    histHead_ = 0;
    histCount_ = 0;
    ppgHistHead_ = 0;
    ppgHistCount_ = 0;
    for (int i = 0; i < SMOOTH_SIZE; i++) smoothBuf_[i] = 0;
    smoothIdx_ = 0;
    smoothCount_ = 0;
    smoothedLabel_ = 0;
    everRan_ = false;
    lastProb_ = 0.0f;
}
