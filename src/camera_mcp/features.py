from __future__ import annotations

import xml.etree.ElementTree as ET

from .models import GenICamFeature


FEATURE_TAGS = {
    "Integer": "int",
    "IntReg": "int",
    "MaskedIntReg": "int",
    "Float": "float",
    "FloatReg": "float",
    "Enumeration": "enum",
    "Boolean": "bool",
    "Command": "command",
    "StringReg": "string",
    "String": "string",
    "Category": "category",
}


class GenICamXmlAnalyzer:
    """解析相机内部 GenICam XML，给 Agent/UI 提供能力清单。"""

    def list_features(self, xml_text: str, limit: int = 500) -> list[GenICamFeature]:
        root = ET.fromstring(xml_text)
        features: list[GenICamFeature] = []
        for element in root.iter():
            tag = _strip_namespace(element.tag)
            feature_type = FEATURE_TAGS.get(tag)
            name = element.attrib.get("Name")
            if not feature_type or not name:
                continue
            features.append(GenICamFeature(name=name, type=feature_type))
            if len(features) >= limit:
                break
        return features


def _strip_namespace(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag
