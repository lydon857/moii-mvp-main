//go:build darwin

package service

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// Install 写入 launchd plist 到 /Library/LaunchDaemons 并加载。需 root。
func Install(s Spec) error {
	if os.Geteuid() != 0 {
		return fmt.Errorf("需要 root 权限注册 launchd 服务（请用 sudo）")
	}
	if err := os.MkdirAll(filepath.Dir(s.LogFile), 0o755); err != nil {
		return fmt.Errorf("create log dir: %w", err)
	}
	label := s.Name
	plistPath := fmt.Sprintf("/Library/LaunchDaemons/%s.plist", label)

	args := append([]string{s.ExecPath}, s.Args...)
	var argXML strings.Builder
	for _, a := range args {
		fmt.Fprintf(&argXML, "    <string>%s</string>\n", xmlEscape(a))
	}

	plist := fmt.Sprintf(`<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>%s</string>
  <key>ProgramArguments</key>
  <array>
%s  </array>
  <key>WorkingDirectory</key>
  <string>%s</string>
  <key>StandardOutPath</key>
  <string>%s</string>
  <key>StandardErrorPath</key>
  <string>%s</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
</dict>
</plist>
`, label, argXML.String(), s.WorkDir, s.LogFile, s.LogFile)

	if err := os.WriteFile(plistPath, []byte(plist), 0o644); err != nil {
		return fmt.Errorf("write plist: %w", err)
	}
	_ = run("launchctl", "unload", plistPath)
	return run("launchctl", "load", "-w", plistPath)
}

func Uninstall(name string) error {
	if os.Geteuid() != 0 {
		return fmt.Errorf("需要 root 权限")
	}
	plistPath := fmt.Sprintf("/Library/LaunchDaemons/%s.plist", name)
	_ = run("launchctl", "unload", plistPath)
	return os.Remove(plistPath)
}

func Status(name string) (string, error) {
	out, err := exec.Command("launchctl", "list", name).CombinedOutput()
	if err != nil {
		return "not loaded", nil
	}
	return strings.TrimSpace(string(out)), nil
}

func xmlEscape(s string) string {
	r := strings.NewReplacer("&", "&amp;", "<", "&lt;", ">", "&gt;", `"`, "&quot;")
	return r.Replace(s)
}

func run(name string, args ...string) error {
	cmd := exec.Command(name, args...)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	return cmd.Run()
}
