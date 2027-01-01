package com.usbtests.roleswap;

import android.app.Activity;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.Log;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

public class MainActivity extends Activity implements Runner.Listener {
    private static final int LOG_LIMIT = 20000;
    private final Handler main = new Handler(Looper.getMainLooper());
    private Usb usb;
    private boolean control;
    private Runner runner;
    private Usb.Role last;
    private int changes;
    private TextView status, progressText, summary, log;
    private ProgressBar bar;
    private EditText count;
    private CheckBox data, power;
    private Button start, stop;

    private final Runnable poll = new Runnable() {
        @Override public void run() {
            refresh();
            main.postDelayed(this, 200);
        }
    };

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        usb = new Usb(this);
        control = usb.canControl();

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = Math.round(16 * getResources().getDisplayMetrics().density);
        root.setPadding(pad, pad, pad, pad);

        TextView mode = text(root, 14);
        mode.setText(control ? "제어 모드: 이 폰에서 역할 전환을 실행합니다"
                : "관찰 모드: 전환 권한이 없어 이 폰의 상태만 표시합니다");
        status = text(root, 22);
        status.setTypeface(Typeface.DEFAULT_BOLD);

        if (control) {
            LinearLayout opts = row(root);
            data = check(opts, "데이터");
            power = check(opts, "전원");
            count = new EditText(this);
            count.setInputType(InputType.TYPE_CLASS_NUMBER);
            count.setText("10");
            count.setContentDescription("반복 횟수");
            count.setMinEms(3);
            opts.addView(count);
            TextView unit = new TextView(this);
            unit.setText("회");
            opts.addView(unit);

            LinearLayout buttons = row(root);
            start = button(buttons, "시험 시작", v -> begin());
            stop = button(buttons, "중단", v -> {
                if (runner != null) runner.stop();
                stop.setEnabled(false);
            });
            stop.setEnabled(false);

            bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
            root.addView(bar);
            progressText = text(root, 16);
            progressText.setText("대기 중");
        }
        summary = text(root, 14);
        log = new TextView(this);
        log.setTextSize(12);
        log.setTypeface(Typeface.MONOSPACE);
        log.setTextIsSelectable(true);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(log);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        root.setFitsSystemWindows(true);
        setContentView(root);
    }

    private TextView text(LinearLayout parent, int sp) {
        TextView t = new TextView(this);
        t.setTextSize(sp);
        parent.addView(t);
        return t;
    }

    private LinearLayout row(LinearLayout parent) {
        LinearLayout r = new LinearLayout(this);
        parent.addView(r);
        return r;
    }

    private CheckBox check(LinearLayout parent, String label) {
        CheckBox c = new CheckBox(this);
        c.setText(label);
        c.setChecked(true);
        parent.addView(c);
        return c;
    }

    private Button button(LinearLayout parent, String label, View.OnClickListener l) {
        Button x = new Button(this);
        x.setText(label);
        x.setOnClickListener(l);
        parent.addView(x);
        return x;
    }

    @Override protected void onStart() { super.onStart(); main.post(poll); }

    @Override protected void onStop() { main.removeCallbacks(poll); super.onStop(); }

    @Override protected void onDestroy() {
        if (runner != null) runner.stop(); // 시작 역할로 되돌린 뒤 끝난다
        super.onDestroy();
    }

    private void refresh() {
        Usb.Role r;
        try {
            r = control ? usb.role() : usb.guess();
        } catch (Exception e) {
            status.setText("USB 상태를 읽을 수 없음: " + e);
            return;
        }
        String link = r.data == 0 ? null : usb.link(r.data);
        status.setText(!r.known() ? "연결 안 됨"
                : "이 폰 " + r + (control ? "\n상대 " + r.partner() : " (추정)")
                + "\nUSB 데이터 " + (link != null ? "인식됨" : "인식 안 됨"));
        if (!control && !r.equals(last)) {
            if (last != null) changes++;
            onLine((last == null ? "현재 " : last + " → ") + r);
            summary.setText("상태 변화 " + changes + "번");
        }
        last = r;
    }

    private void begin() {
        int n;
        try { n = Integer.parseInt(count.getText().toString()); } catch (NumberFormatException e) { n = 0; }
        if (n < 1 || n > 1000 || !(data.isChecked() || power.isChecked())) {
            progressText.setText("횟수(1~1000)와 시험 종류를 확인하세요");
            return;
        }
        log.setText("");
        summary.setText("");
        running(true);
        runner = new Runner(usb, n, data.isChecked(), power.isChecked(), getExternalFilesDir(null), this);
        new Thread(runner, "roleswap").start();
    }

    private void running(boolean on) {
        start.setEnabled(!on);
        stop.setEnabled(on);
        data.setEnabled(!on);
        power.setEnabled(!on);
        count.setEnabled(!on);
    }

    @Override public void onLine(String s) {
        String line = new SimpleDateFormat("HH:mm:ss.SSS", Locale.US).format(new Date()) + " " + s + "\n";
        if (!control) Log.i(Runner.TAG, "OBSERVED " + s);
        main.post(() -> { // 최신 기록이 위로 오게 한다
            CharSequence old = log.getText();
            log.setText(line + old.subSequence(0, Math.min(old.length(), LOG_LIMIT)));
        });
    }

    @Override public void onProgress(int done, int total, int passed) {
        main.post(() -> {
            bar.setMax(total);
            bar.setProgress(done);
            progressText.setText("진행 " + done + "/" + total + "   성공 " + passed + "   실패 " + (done - passed));
        });
    }

    @Override public void onFinish(String s) {
        main.post(() -> {
            runner = null;
            running(false);
            summary.setText(s);
        });
    }
}
