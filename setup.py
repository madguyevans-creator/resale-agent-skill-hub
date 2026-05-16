# broker-core: Shared engine for SkillHub Smart Resale skills

from setuptools import setup, find_packages

setup(
    name="broker-core",
    version="0.1.0",
    packages=find_packages(),
    install_requires=[
        "playwright>=1.40.0",
        "requests>=2.31.0",
    ],
    author="Lianyan Han",
    description="Shared engine for the SkillHub Multi-Platform Smart Resale Agent — session management, platform API clients, state persistence, and scheduling.",
    python_requires=">=3.9",
    entry_points={
        "console_scripts": [
            "skillhub-mcp=broker_core.mcp_server:main",
        ],
    },
)
