//go:build windows

package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"unsafe"
)

func showError(message string) {
	dialog := syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW")
	text, _ := syscall.UTF16PtrFromString(strings.ReplaceAll(message, "\x00", ""))
	title, _ := syscall.UTF16PtrFromString("Multi-Account Quick Login Tool")
	dialog.Call(0, uintptr(unsafe.Pointer(text)), uintptr(unsafe.Pointer(title)), 0x10)
}

func main() {
	executable, err := os.Executable()
	if err != nil {
		showError("Không tìm thấy thư mục Multi-Account Quick Login Tool.")
		return
	}
	root := filepath.Dir(executable)
	python := filepath.Join(root, "runtime", "python.exe")
	app := filepath.Join(root, "app", "quick_login.py")
	for _, path := range []string{python, app} {
		if _, err := os.Stat(path); err != nil {
			showError("Hãy chọn Giải nén tất cả (Extract all) rồi mở Multi-Account Quick Login Tool.exe trong thư mục đã giải nén.")
			return
		}
	}
	command := exec.Command(python, "-EsB", app)
	command.Dir = root
	command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	output, err := command.CombinedOutput()
	if err != nil {
		message := strings.TrimSpace(string(output))
		if message == "" {
			message = err.Error()
		}
		showError("Không thể mở Multi-Account Quick Login Tool.\n\n" + message)
	}
}
