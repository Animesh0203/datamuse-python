from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as f:
    long_description = f.read()

setup(
    name="datamuse-python",
    version="2.0.0",
    description="A clean Python wrapper for the Datamuse word-finding API.",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Animesh Srivastava",
    author_email="animeshsrivastavaofficial@gmail.com",
    packages=find_packages(),
    python_requires=">=3.9",
    install_requires=[
        "requests>=2.0.0",
    ],
    url="https://github.com/Animesh0203/datamuse-python",
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
    ],
)