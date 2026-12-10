from collections.abc import Iterator
from dataclasses import dataclass
from types import MappingProxyType
from xml.parsers import expat

from m06_harvest_core.contracts import ProviderResponseInvalid

NAMESPACE_SEPARATOR: str = " "


@dataclass(frozen=True)
class XmlNode:
    tag: str
    attrib: MappingProxyType[str, str]
    fragments: tuple["str | XmlNode", ...]

    @property
    def local_name(self) -> str:
        if NAMESPACE_SEPARATOR in self.tag:
            return self.tag.rsplit(NAMESPACE_SEPARATOR, maxsplit=1)[-1]
        return self.tag

    @property
    def children(self) -> tuple["XmlNode", ...]:
        return tuple(item for item in self.fragments if isinstance(item, XmlNode))

    def direct_text(self) -> str:
        return "".join(item for item in self.fragments if isinstance(item, str)).strip()

    def all_text(self) -> str:
        pieces: list[str] = []
        for item in self.fragments:
            if isinstance(item, str):
                pieces.append(item)
            else:
                pieces.append(item.all_text())
        return "".join(pieces)

    def find_child(self, local_name: str) -> "XmlNode | None":
        for child in self.children:
            if child.local_name == local_name:
                return child
        return None

    def find_children(self, local_name: str) -> tuple["XmlNode", ...]:
        return tuple(child for child in self.children if child.local_name == local_name)

    def iter_descendants(self, local_name: str) -> Iterator["XmlNode"]:
        for child in self.children:
            if child.local_name == local_name:
                yield child
            yield from child.iter_descendants(local_name)


@dataclass
class _MutableXmlFrame:
    tag: str
    attrib: dict[str, str]
    fragments: list[str | XmlNode]

    def freeze(self) -> XmlNode:
        return XmlNode(
            tag=self.tag,
            attrib=MappingProxyType(dict(self.attrib)),
            fragments=tuple(self.fragments),
        )


class _SafeXmlTreeBuilder:
    def __init__(self, source_name: str) -> None:
        self._source_name = source_name
        self._stack: list[_MutableXmlFrame] = []
        self.root: XmlNode | None = None

    def start_element(self, name: str, attrs: dict[str, str]) -> None:
        self._stack.append(_MutableXmlFrame(tag=name, attrib=attrs, fragments=[]))

    def end_element(self, _name: str) -> None:
        finished = self._stack.pop().freeze()
        if self._stack:
            self._stack[-1].fragments.append(finished)
        else:
            self.root = finished

    def char_data(self, data: str) -> None:
        if self._stack:
            self._stack[-1].fragments.append(data)

    def reject_entity(self, *_args: object) -> None:
        message = f"{self._source_name} XML contains a forbidden entity declaration"
        raise ProviderResponseInvalid(message)

    def reject_external_entity(self, *_args: object) -> int:
        message = f"{self._source_name} XML contains a forbidden external entity reference"
        raise ProviderResponseInvalid(message)


def parse_xml(xml_text: str, source_name: str) -> XmlNode:
    builder = _SafeXmlTreeBuilder(source_name)
    parser = expat.ParserCreate(namespace_separator=NAMESPACE_SEPARATOR)
    parser.StartElementHandler = builder.start_element
    parser.EndElementHandler = builder.end_element
    parser.CharacterDataHandler = builder.char_data
    parser.EntityDeclHandler = builder.reject_entity
    parser.UnparsedEntityDeclHandler = builder.reject_entity
    parser.NotationDeclHandler = builder.reject_entity
    parser.ExternalEntityRefHandler = builder.reject_external_entity
    is_final = True
    try:
        parser.Parse(xml_text, is_final)
    except expat.ExpatError as error:
        message = f"{source_name} returned malformed XML: {error}"
        raise ProviderResponseInvalid(message) from error
    if builder.root is None:
        message = f"{source_name} returned empty XML"
        raise ProviderResponseInvalid(message)
    return builder.root
