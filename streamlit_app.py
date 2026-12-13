"""Streamlit Community Cloud 入口。公开额度控制不依赖额外的密钥配置。"""

import app
import demo_limits

demo_limits.PUBLIC = True
app.main()
