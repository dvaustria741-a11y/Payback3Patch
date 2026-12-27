package net.apex_designs.pb3;

import android.app.ActivityManager;
import android.app.Application;
import android.app.ApplicationExitInfo;
import android.content.ContentResolver;
import android.content.ContentUris;
import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.security.MessageDigest;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Crash-hunting logger, injected by scripts/build.sh (P3_LOG=0 disables). Needs no root and no permission.
 *
 * Every launch writes Download/Payback3_log_<time>.txt with
 *   - device / app / signing-certificate info,
 *   - what ended the previous run (ApplicationExitInfo: crash, native crash, ANR, killed ...),
 *   - the app's own logcat (Android only shows an app its own log lines; the ring buffer also holds the end of the previous run),
 *   - Java stack dumps of all threads when the UI thread stops answering for 5 s,
 *   - uncaught Java exceptions.
 * A native-crash or ANR trace of the previous run is saved next to it as Download/Payback3_trace_<time>_<reason>.bin.
 * The newest 6 files of each kind are kept. Everything is wrapped in try/catch: the logger must never be the thing that crashes the game.
 */
public final class P3Log {
    private static final String PREFIX_LOG = "Payback3_log_";
    private static final String PREFIX_TRACE = "Payback3_trace_";
    private static final long CAP = 40L * 1024 * 1024;
    private static final int KEEP = 6;

    private static final Object LOCK = new Object();
    private static final List<String> PENDING = new ArrayList<String>();
    private static boolean started;
    private static BufferedWriter out;
    private static long written;
    private static volatile long lastBeat;

    private P3Log() {}

    /** Called first thing from Application.attachBaseContext (hook added by build.sh). */
    public static void start(final Context ctx) {
        try {
            if (started || ctx == null) return;
            if (Build.VERSION.SDK_INT < 29) return; // MediaStore.Downloads needs API 29
            if (Build.VERSION.SDK_INT >= 28) {
                String proc = Application.getProcessName();
                if (proc != null && !proc.equals(ctx.getPackageName())) return; // only the main process
            }
            started = true;
            installExceptionHandler();
            Thread t = new Thread(new Runnable() {
                public void run() {
                    try {
                        init(ctx);
                    } catch (Throwable e) {
                        log("P3Log init failed: " + stack(e));
                    }
                }
            }, "p3log-init");
            t.setDaemon(true);
            t.start();
        } catch (Throwable ignored) {
        }
    }

    private static void installExceptionHandler() {
        final Thread.UncaughtExceptionHandler prev = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler(new Thread.UncaughtExceptionHandler() {
            public void uncaughtException(Thread t, Throwable e) {
                try {
                    log("UNCAUGHT JAVA EXCEPTION in thread '" + t.getName() + "':\n" + stack(e));
                } catch (Throwable ignored) {
                }
                if (prev != null) prev.uncaughtException(t, e);
            }
        });
    }

    private static void init(Context ctx) throws Exception {
        ContentResolver cr = ctx.getContentResolver();
        String ts = new SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(new Date());

        Uri uri = create(cr, PREFIX_LOG + ts + ".txt", "text/plain");
        if (uri == null) return;
        OutputStream os = cr.openOutputStream(uri, "w");
        if (os == null) return;
        synchronized (LOCK) {
            out = new BufferedWriter(new OutputStreamWriter(os, "UTF-8"), 16384);
            for (String s : PENDING) writeLocked(s);
            PENDING.clear();
        }

        log("=== Payback 3 patch log " + ts + " ===");
        try {
            header(ctx);
        } catch (Throwable e) {
            log("header failed: " + stack(e));
        }
        try {
            if (Build.VERSION.SDK_INT >= 30) Exits.report(ctx, cr, ts);
        } catch (Throwable e) {
            log("exit info failed: " + stack(e));
        }
        try {
            cleanup(cr, PREFIX_LOG);
            cleanup(cr, PREFIX_TRACE);
        } catch (Throwable e) {
            log("cleanup failed: " + stack(e));
        }
        startWatchdog();
        streamLogcat();
    }

    // ---------------------------------------------------------------- header

    private static void header(Context ctx) throws Exception {
        PackageManager pm = ctx.getPackageManager();
        String pkg = ctx.getPackageName();
        log("device: " + Build.MANUFACTURER + " " + Build.MODEL + ", Android " + Build.VERSION.RELEASE + " (API " + Build.VERSION.SDK_INT + ")");
        log("fingerprint: " + Build.FINGERPRINT);
        PackageInfo pi = pm.getPackageInfo(pkg, Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : 0);
        log("app: " + pkg + " versionName=" + pi.versionName + " versionCode=" + pi.versionCode);
        if (Build.VERSION.SDK_INT >= 28 && pi.signingInfo != null) {
            Signature[] sigs = pi.signingInfo.getApkContentsSigners();
            for (Signature s : sigs) {
                byte[] d = MessageDigest.getInstance("SHA-256").digest(s.toByteArray());
                log("signing cert SHA-256: " + hex(d));
            }
        }
        try {
            if (Build.VERSION.SDK_INT >= 30) log("installer: " + pm.getInstallSourceInfo(pkg).getInstallingPackageName());
        } catch (Throwable ignored) {
        }
        String[] others = {"com.google.android.gms", "com.google.android.play.games", "com.android.vending"};
        for (String o : others) {
            try {
                PackageInfo p = pm.getPackageInfo(o, 0);
                log(o + " " + p.versionName);
            } catch (Throwable e) {
                log(o + " (not visible to this app)");
            }
        }
    }

    // ---------------------------------------------------------------- previous exit reasons (API 30+, separate class so older Androids never load it)

    private static final class Exits {
        static String reasonName(int r) {
            switch (r) {
                case 0: return "UNKNOWN";
                case 1: return "EXIT_SELF";
                case 2: return "SIGNALED";
                case 3: return "LOW_MEMORY";
                case 4: return "CRASH (Java)";
                case 5: return "CRASH_NATIVE";
                case 6: return "ANR";
                case 7: return "INITIALIZATION_FAILURE";
                case 8: return "PERMISSION_CHANGE";
                case 9: return "EXCESSIVE_RESOURCE_USAGE";
                case 10: return "USER_REQUESTED";
                case 11: return "USER_STOPPED";
                case 12: return "DEPENDENCY_DIED";
                case 13: return "OTHER";
                case 14: return "FREEZER";
                case 15: return "PACKAGE_STATE_CHANGE";
                case 16: return "PACKAGE_UPDATED";
                default: return "reason#" + r;
            }
        }

        static void report(Context ctx, ContentResolver cr, String ts) throws Exception {
            ActivityManager am = (ActivityManager) ctx.getSystemService(Context.ACTIVITY_SERVICE);
            if (am == null) return;
            SharedPreferences sp = ctx.getSharedPreferences("p3log", Context.MODE_PRIVATE);
            long last = sp.getLong("lastExit", 0L);
            List<ApplicationExitInfo> list = am.getHistoricalProcessExitReasons(ctx.getPackageName(), 0, 6);
            long newest = last;
            log("--- how earlier runs ended (newest first, only ones not reported before) ---");
            int n = 0;
            for (ApplicationExitInfo i : list) {
                if (i.getTimestamp() <= last) continue;
                n++;
                if (i.getTimestamp() > newest) newest = i.getTimestamp();
                String rn = reasonName(i.getReason());
                log("exit: " + new SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(new Date(i.getTimestamp()))
                        + " process=" + i.getProcessName() + " reason=" + rn + " status=" + i.getStatus()
                        + " importance=" + i.getImportance() + " pss=" + i.getPss() + "KB rss=" + i.getRss() + "KB");
                log("      description: " + i.getDescription());
                int r = i.getReason();
                if (r == 5 || r == 6) { // native crash tombstone (protobuf) or ANR trace (text)
                    InputStream in = null;
                    try {
                        in = i.getTraceInputStream();
                        if (in != null) {
                            ByteArrayOutputStream bo = new ByteArrayOutputStream();
                            byte[] buf = new byte[16384];
                            int k;
                            while ((k = in.read(buf)) > 0 && bo.size() < 3 * 1024 * 1024) bo.write(buf, 0, k);
                            String name = PREFIX_TRACE + ts + "_" + (r == 5 ? "native_crash" : "anr") + "_" + n + ".bin";
                            Uri u = create(cr, name, "application/octet-stream");
                            if (u != null) {
                                OutputStream o = cr.openOutputStream(u, "w");
                                if (o != null) {
                                    o.write(bo.toByteArray());
                                    o.close();
                                    log("      saved trace (" + bo.size() + " bytes): Download/" + name);
                                }
                            }
                        } else {
                            log("      (no trace attached)");
                        }
                    } catch (Throwable e) {
                        log("      trace failed: " + e);
                    } finally {
                        try {
                            if (in != null) in.close();
                        } catch (Throwable ignored) {
                        }
                    }
                }
            }
            if (n == 0) log("(nothing new)");
            sp.edit().putLong("lastExit", newest).apply();
        }
    }

    // ---------------------------------------------------------------- UI-thread watchdog

    private static void startWatchdog() {
        final Handler h = new Handler(Looper.getMainLooper());
        lastBeat = System.currentTimeMillis();
        h.post(new Runnable() {
            public void run() {
                lastBeat = System.currentTimeMillis();
                h.postDelayed(this, 1000);
            }
        });
        Thread w = new Thread(new Runnable() {
            public void run() {
                int dumps = 0;
                long lastDump = 0;
                while (true) {
                    try {
                        Thread.sleep(1000);
                        long now = System.currentTimeMillis();
                        if (now - lastBeat > 5000 && now - lastDump > 20000 && dumps < 6) {
                            dumps++;
                            lastDump = now;
                            dumpThreads("UI THREAD DID NOT ANSWER FOR " + ((now - lastBeat) / 1000) + " s");
                        }
                    } catch (Throwable e) {
                        return;
                    }
                }
            }
        }, "p3log-watchdog");
        w.setDaemon(true);
        w.start();
    }

    private static void dumpThreads(String why) {
        StringBuilder sb = new StringBuilder("=== " + why + " : Java thread dump ===\n");
        Thread main = Looper.getMainLooper().getThread();
        sb.append("main thread (").append(main.getState()).append("):\n");
        for (StackTraceElement e : main.getStackTrace()) sb.append("    at ").append(e).append('\n');
        for (Map.Entry<Thread, StackTraceElement[]> en : Thread.getAllStackTraces().entrySet()) {
            Thread t = en.getKey();
            if (t == main) continue;
            sb.append("thread '").append(t.getName()).append("' (").append(t.getState()).append("):\n");
            StackTraceElement[] fr = en.getValue();
            for (int i = 0; i < fr.length && i < 25; i++) sb.append("    at ").append(fr[i]).append('\n');
        }
        log(sb.toString());
    }

    // ---------------------------------------------------------------- logcat of this app

    private static void streamLogcat() {
        try {
            log("=== logcat of this app follows (also holds the end of earlier runs while the system buffer still has it) ===");
            Process p = new ProcessBuilder("logcat", "-v", "threadtime").redirectErrorStream(true).start();
            BufferedReader r = new BufferedReader(new InputStreamReader(p.getInputStream(), "UTF-8"), 65536);
            String line;
            while ((line = r.readLine()) != null) {
                synchronized (LOCK) {
                    if (written > CAP) {
                        writeLocked("log size cap reached, logging stopped\n");
                        flushLocked();
                        break;
                    }
                    writeLocked(line + "\n");
                    if (!r.ready()) flushLocked();
                }
            }
            p.destroy();
        } catch (Throwable e) {
            log("logcat reader stopped: " + stack(e));
        }
    }

    // ---------------------------------------------------------------- file helpers

    private static void log(String s) {
        try {
            String line = new SimpleDateFormat("HH:mm:ss.SSS", Locale.US).format(new Date()) + " P3 " + s + "\n";
            synchronized (LOCK) {
                if (out == null) {
                    if (PENDING.size() < 500) PENDING.add(line);
                    return;
                }
                writeLocked(line);
                flushLocked();
            }
        } catch (Throwable ignored) {
        }
    }

    private static void writeLocked(String s) {
        try {
            out.write(s);
            written += s.length();
        } catch (Throwable ignored) {
        }
    }

    private static void flushLocked() {
        try {
            out.flush();
        } catch (Throwable ignored) {
        }
    }

    private static Uri create(ContentResolver cr, String name, String mime) {
        ContentValues v = new ContentValues();
        v.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        v.put(MediaStore.MediaColumns.MIME_TYPE, mime);
        v.put(MediaStore.MediaColumns.RELATIVE_PATH, "Download/");
        return cr.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, v);
    }

    private static void cleanup(ContentResolver cr, String prefix) {
        Cursor c = cr.query(MediaStore.Downloads.EXTERNAL_CONTENT_URI,
                new String[]{MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME},
                MediaStore.MediaColumns.DISPLAY_NAME + " LIKE ?", new String[]{prefix + "%"},
                MediaStore.MediaColumns.DISPLAY_NAME + " DESC");
        if (c == null) return;
        try {
            int idx = 0;
            while (c.moveToNext()) {
                if (++idx > KEEP) {
                    cr.delete(ContentUris.withAppendedId(MediaStore.Downloads.EXTERNAL_CONTENT_URI, c.getLong(0)), null, null);
                }
            }
        } finally {
            c.close();
        }
    }

    private static String stack(Throwable e) {
        StringWriter sw = new StringWriter();
        e.printStackTrace(new PrintWriter(sw));
        return sw.toString();
    }

    private static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder();
        for (byte x : b) sb.append(String.format(Locale.US, "%02x", x));
        return sb.toString();
    }
}
