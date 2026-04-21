// Package service 跨平台系统服务注册（systemd / launchd / Windows Service）。
//
// install: 注册 watch 子命令为开机自启常驻进程
// uninstall: 卸载
// status: 查询当前状态
//
// 各平台实现见 service_linux.go / service_darwin.go / service_windows.go
package service

// Spec 描述要注册的服务。
type Spec struct {
	Name        string   // 服务名（systemd: moii-cli.service / launchd: com.moii.cli / windows: MOII-CLI）
	Description string
	ExecPath    string   // moii-cli 二进制绝对路径
	Args        []string // 例如 ["watch", "--interval", "30m"]
	WorkDir     string   // 工作目录（项目根，便于读 .env.production）
	LogFile     string   // 输出日志路径（stdout/stderr 都重定向）
}
