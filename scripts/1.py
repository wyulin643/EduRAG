import sys
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI

from common.settings import settings


def get_weather(city: str) -> str:
    """获取指定城市的天气。"""
    return f"{city} 总是阳光明媚！"


# DeepSeek 官方 API（OpenAI 兼容格式），配置见项目根目录 .env
model = ChatOpenAI(
    base_url=settings.deepseek_base_url,
    model=settings.deepseek_model,
    api_key=settings.deepseek_api_key,
    temperature=0,
    extra_body={"thinking": {"type": "disabled"}},  # 关闭思考模式；不传则默认开启
)

agent = create_agent(
    model=model,
    tools=[get_weather],
    system_prompt="你是一名乐于助人的助手",
)

result = agent.invoke(
    {"messages": [{"role": "user", "content": "旧金山的天气怎么样？"}]}
)
print(result["messages"][-1].content_blocks)
