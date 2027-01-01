package com.usbtests.roleswap;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.hardware.usb.UsbManager;
import android.os.BatteryManager;
import java.util.List;
import java.util.TreeSet;

/** USB 역할 조회와 전환. 포트 API는 SystemApi라서 리플렉션으로 호출한다. */
final class Usb {
    static final int SOURCE = 1, SINK = 2; // UsbPortStatus.POWER_ROLE_*
    static final int HOST = 1, DEVICE = 2; // UsbPortStatus.DATA_ROLE_*

    static final class Role {
        final int power, data;
        Role(int power, int data) { this.power = power; this.data = data; }
        boolean known() { return power != 0 && data != 0; }
        Role flipData() { return new Role(power, 3 - data); }
        Role flipPower() { return new Role(3 - power, data); }
        Role partner() { return known() ? new Role(3 - power, 3 - data) : this; }
        @Override public boolean equals(Object o) {
            return o instanceof Role && ((Role) o).power == power && ((Role) o).data == data;
        }
        @Override public int hashCode() { return power * 3 + data; }
        @Override public String toString() {
            return (power == SOURCE ? "source" : power == SINK ? "sink" : "-") + "/"
                    + (data == HOST ? "host" : data == DEVICE ? "device" : "-");
        }
    }

    private final Context ctx;
    private final UsbManager usb;

    Usb(Context c) {
        ctx = c.getApplicationContext();
        usb = (UsbManager) ctx.getSystemService(Context.USB_SERVICE);
    }

    boolean canControl() {
        return ctx.checkSelfPermission("android.permission.MANAGE_USB")
                == PackageManager.PERMISSION_GRANTED;
    }

    private static Object call(Object o, String name) throws ReflectiveOperationException {
        return o.getClass().getMethod(name).invoke(o);
    }

    private static int num(Object o, String name) throws ReflectiveOperationException {
        return (Integer) call(o, name);
    }

    /** 연결된 포트. 없으면 null. */
    private Object port() throws ReflectiveOperationException {
        for (Object p : (List<?>) call(usb, "getPorts")) {
            Object s = call(p, "getStatus");
            if (s != null && (Boolean) call(s, "isConnected")) return p;
        }
        return null;
    }

    /** 제어 모드: 시스템이 보고하는 실제 역할. */
    Role role() throws ReflectiveOperationException {
        Object p = port();
        Object s = p == null ? null : call(p, "getStatus");
        return s == null ? new Role(0, 0)
                : new Role(num(s, "getCurrentPowerRole"), num(s, "getCurrentDataRole"));
    }

    boolean supports(Role r) throws ReflectiveOperationException {
        Object p = port();
        Object s = p == null ? null : call(p, "getStatus");
        return s != null && (Boolean) s.getClass()
                .getMethod("isRoleCombinationSupported", int.class, int.class)
                .invoke(s, r.power, r.data);
    }

    void setRole(Role r) throws ReflectiveOperationException {
        Object p = port();
        if (p == null) throw new IllegalStateException("USB-C 연결이 끊겼습니다");
        p.getClass().getMethod("setRoles", int.class, int.class).invoke(p, r.power, r.data);
    }

    private Intent sticky(String action) {
        return ctx.registerReceiver(null, new IntentFilter(action));
    }

    private boolean usbState(String extra) {
        Intent i = sticky("android.hardware.usb.action.USB_STATE");
        return i != null && i.getBooleanExtra(extra, false);
    }

    /** 관찰 모드: 권한 없이 볼 수 있는 정보로 추정한 역할. */
    Role guess() {
        int data = !usb.getDeviceList().isEmpty() || usbState("host_connected") ? HOST
                : usbState("connected") ? DEVICE : 0;
        Intent b = sticky(Intent.ACTION_BATTERY_CHANGED);
        boolean plugged = b != null && b.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0;
        return new Role(data == 0 ? 0 : plugged ? SINK : SOURCE, data);
    }

    /** 이 역할에서 상대와 USB 데이터가 인식됐으면 식별 문자열, 아니면 null. */
    String link(int dataRole) {
        if (dataRole == HOST) {
            // 장치 이름에 번호가 들어 있어 재인식되면 값이 바뀐다
            TreeSet<String> names = new TreeSet<>(usb.getDeviceList().keySet());
            return names.isEmpty() ? null : names.toString();
        }
        return usbState("configured") ? "configured" : null;
    }
}
