const ZH_ERRORS = {
  'This email is not registered': '该邮箱尚未注册',
  'Incorrect password': '密码错误',
  'This email is already registered': '该邮箱已注册',
  'This email is already verified. Please sign in.': '该邮箱已验证，请直接登录',
  'The code is invalid or has expired': '验证码无效或已过期',
  'Incorrect code': '验证码错误',
  'Too many incorrect attempts. Please request a new code.': '错误次数过多，请重新获取验证码',
  'Too many attempts. Please try again later.': '尝试次数过多，请稍后再试',
  'Current password is incorrect': '当前密码错误',
  'Network connection failed. Please check your connection and try again.': '网络连接失败，请检查网络后重试',
  'Service unavailable. Please try again later.': '服务暂时不可用，请稍后重试',
  'Request failed. Please try again.': '请求失败，请重试',
  'Enter a valid email address': '请输入有效的邮箱地址',
  'Password does not meet the requirements': '密码不符合要求',
  'Invalid input': '输入内容无效',
}

export function localizeError(message, locale) {
  return String(locale).toLowerCase().startsWith('zh') ? (ZH_ERRORS[message] || message) : message
}
