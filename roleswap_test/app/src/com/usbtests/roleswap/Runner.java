package com.usbtests.roleswap;

import android.os.SystemClock;
import android.util.Log;
import java.io.File;
import java.io.PrintWriter;
import java.lang.reflect.InvocationTargetException;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;

/** 역할 전환 반복 시험. 1회 = 전환 + 복귀. 끝나거나 중단되면 시작 역할로 되돌린다. */
final class Runner implements Runnable {
    static final String TAG = "RoleSwapApp";
    private static final long TIMEOUT = 8000, HOLD = 500;
    private static final int MAX_MISSES = 4;

    interface Listener {
        void onLine(String line);
        void onProgress(int done, int total, int passed);
        void onFinish(String summary);
    }

    private final Usb usb;
    private final int rounds;
    private final boolean[] kinds; // {데이터, 전원}
    private final File dir;
    private final Listener ui;
    private volatile boolean stop;
    private int done, passed;
    private final int total;

    Runner(Usb usb, int rounds, boolean data, boolean power, File dir, Listener ui) {
        this.usb = usb;
        this.rounds = rounds;
        this.kinds = new boolean[] {data, power};
        this.dir = dir;
        this.ui = ui;
        total = rounds * 2 * ((data ? 1 : 0) + (power ? 1 : 0));
    }

    void stop() { stop = true; }

    private void say(String s) {
        Log.i(TAG, s);
        ui.onLine(s);
    }

    private static String why(Throwable t) {
        Throwable c = t instanceof InvocationTargetException && t.getCause() != null ? t.getCause() : t;
        return c.getClass().getSimpleName() + ": " + c.getMessage();
    }

    @Override public void run() {
        Stats result = new Stats();
        String note = "";
        Usb.Role base = null;
        String stamp = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(new Date());
        File file = new File(dir, stamp + ".csv");
        try (PrintWriter csv = new PrintWriter(file, "UTF-8")) {
            csv.println("mode,round,step,pass,role_ms,usb_ms,usb_kept,role,error");
            base = usb.role();
            if (!base.known()) throw new IllegalStateException("상대 폰이 연결되어 있지 않습니다");
            say("시작 역할 " + base + ", 총 " + total + "번 전환");
            ui.onProgress(0, total, 0);
            int misses = 0;
            outer:
            for (int k = 0; k < 2; k++) {
                if (!kinds[k]) continue;
                Usb.Role swapped = k == 0 ? base.flipData() : base.flipPower();
                if (!usb.supports(swapped)) throw new IllegalStateException(swapped + " 전환을 지원하지 않습니다");
                for (int i = 1; i <= rounds; i++) {
                    for (int s = 0; s < 2; s++) {
                        if (stop) { note = "사용자가 중단함"; break outer; }
                        Step st = transition(s == 0 ? swapped : base);
                        done++;
                        if (st.pass) passed++;
                        result.add(k, s, st);
                        String name = (k == 0 ? "데이터" : "전원") + " " + i + "회 " + (s == 0 ? "전환" : "복귀");
                        say(name + " " + (st.pass ? "성공" : "실패") + "  " + st.role
                                + "  역할 " + ms(st.roleMs) + ", USB " + ms(st.usbMs)
                                + (k == 1 ? (st.kept ? " (끊김 없음)" : " (재인식됨)") : "")
                                + (st.error.isEmpty() ? "" : "  " + st.error));
                        csv.println(String.join(",", k == 0 ? "data" : "power", "" + i,
                                s == 0 ? "swap" : "back", "" + st.pass, "" + st.roleMs, "" + st.usbMs,
                                "" + st.kept, "" + st.role, '"' + st.error.replace('"', '\'') + '"'));
                        csv.flush();
                        ui.onProgress(done, total, passed);
                        misses = st.pass ? 0 : misses + 1;
                        if (misses >= MAX_MISSES) throw new IllegalStateException(misses + "번 연속 실패");
                        if (!st.pass && !restore(base)) throw new IllegalStateException("시작 역할로 복귀 실패");
                    }
                }
            }
        } catch (Exception e) {
            note = "중단: " + why(e);
        }
        String back = base == null || !base.known() ? ""
                : restore(base) ? "시작 역할(" + base + ")로 복귀함" : "시작 역할로 복귀 실패 - 확인 필요";
        String sum = passed + "/" + done + " 성공" + (done < total ? " (계획 " + total + ")" : "")
                + (note.isEmpty() ? "" : "\n" + note) + result.text()
                + (back.isEmpty() ? "" : "\n" + back) + "\n결과 파일: " + file;
        Log.i(TAG, "FINISH " + sum.replace('\n', ' '));
        ui.onFinish(sum);
    }

    private static String ms(long v) { return v < 0 ? "시간 초과" : v + "ms"; }

    private static final class Step {
        boolean pass, kept;
        long roleMs = -1, usbMs = -1;
        Usb.Role role = new Usb.Role(0, 0);
        String error = "";
    }

    private Step transition(Usb.Role want) {
        Step st = new Step();
        try {
            Usb.Role before = usb.role();
            String link = usb.link(before.data);
            Log.i(TAG, "REQUEST " + before + " -> " + want);
            long t0 = SystemClock.elapsedRealtime();
            usb.setRole(want);
            while (st.roleMs < 0 || st.usbMs < 0) {
                long el = SystemClock.elapsedRealtime() - t0;
                if (st.roleMs < 0 && usb.role().equals(want)) {
                    st.roleMs = SystemClock.elapsedRealtime() - t0;
                    Log.i(TAG, "ROLE_CHANGED " + want);
                }
                if (st.roleMs >= 0 && usb.link(want.data) != null) {
                    st.usbMs = SystemClock.elapsedRealtime() - t0;
                    Log.i(TAG, "USB_READY " + want);
                }
                if (el > TIMEOUT) break;
                SystemClock.sleep(20);
            }
            SystemClock.sleep(HOLD); // 바뀐 역할이 유지되는지 확인
            st.role = usb.role();
            String after = usb.link(want.data);
            st.kept = before.data == want.data && link != null && link.equals(after);
            st.pass = st.roleMs >= 0 && st.usbMs >= 0 && after != null && st.role.equals(want);
        } catch (Exception e) {
            st.error = why(e);
        }
        return st;
    }

    private boolean restore(Usb.Role base) {
        for (int i = 0; i < 3; i++) {
            try {
                if (usb.role().equals(base)) return true;
                usb.setRole(base);
            } catch (Exception e) {
                Log.w(TAG, "restore: " + why(e));
            }
            SystemClock.sleep(2000);
        }
        try { return usb.role().equals(base); } catch (Exception e) { return false; }
    }

    /** 종류별 집계. */
    private static final class Stats {
        private final int[] n = new int[4], ok = new int[4], kept = new int[4];
        private final List<List<Long>> t = new ArrayList<>();
        Stats() { for (int i = 0; i < 4; i++) t.add(new ArrayList<>()); }
        void add(int k, int s, Step st) {
            int i = k * 2 + s;
            n[i]++;
            if (st.kept) kept[i]++;
            if (st.pass) { ok[i]++; t.get(i).add(st.roleMs); }
        }
        String text() {
            String[] names = {"데이터 전환", "데이터 복귀", "전원 전환", "전원 복귀"};
            StringBuilder b = new StringBuilder();
            for (int i = 0; i < 4; i++) {
                if (n[i] == 0) continue;
                b.append("\n").append(names[i]).append(" ").append(ok[i]).append("/").append(n[i]);
                List<Long> v = t.get(i);
                if (!v.isEmpty()) {
                    Collections.sort(v);
                    b.append(", 중앙값 ").append(v.get(v.size() / 2)).append("ms (")
                            .append(v.get(0)).append("~").append(v.get(v.size() - 1)).append(")");
                }
                if (i >= 2) b.append(", USB 유지 ").append(kept[i]).append("/").append(n[i]);
            }
            return b.toString();
        }
    }
}
