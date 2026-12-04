"""XML sources of the external data processor for the 1C designer (DumpExternalDataProcessorOrReportToFiles format 2.6).

	python3 connectors/onec/build/make_sources.py <out dir>

Gives <out>/ВыгрузкаДанныхДляBeeOne.xml and <out>/ВыгрузкаДанныхДляBeeOne/Ext/ObjectModule.bsl — without a form: the
object module runs the scheduled call (/C"changes;…") and offers a choice dialog when opened by hand. The designer
builds the .epf from them: 1cv8.exe DESIGNER /F<ib> /LoadExternalDataProcessorOrReportFromFiles <xml> <epf>.
The ids are fixed so that every build gives the same object.
"""
import os
import sys

NAME = "ВыгрузкаДанныхДляBeeOne"
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", NAME)
IDS = {"object": "9b1d2f9e-3c51-4b6e-9d2a-7f0e1b4a6c11", "contained": "4e7a9c2d-0b3f-4d58-a1e6-2c9f8b7d5e22",
	"type": "1f6c8e4b-7a2d-4c93-b5e1-8d0a3f6b9c33", "value": "6a3e1d7c-9b4f-4e20-8c5a-0f2d7b1e4a44"}
CLASS_ID = "c3831ec8-d8d5-4f93-8a22-f9bfae07327f"  # ExternalDataProcessor

XML = """<?xml version="1.0" encoding="UTF-8"?>
<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses" xmlns:app="http://v8.1c.ru/8.2/managed-application/core" xmlns:cfg="http://v8.1c.ru/8.1/data/enterprise/current-config" xmlns:cmi="http://v8.1c.ru/8.2/managed-application/cmi" xmlns:ent="http://v8.1c.ru/8.1/data/enterprise" xmlns:lf="http://v8.1c.ru/8.2/managed-application/logform" xmlns:style="http://v8.1c.ru/8.1/data/ui/style" xmlns:sys="http://v8.1c.ru/8.1/data/ui/fonts/system" xmlns:v8="http://v8.1c.ru/8.1/data/core" xmlns:v8ui="http://v8.1c.ru/8.1/data/ui" xmlns:web="http://v8.1c.ru/8.1/data/ui/colors/web" xmlns:win="http://v8.1c.ru/8.1/data/ui/colors/windows" xmlns:xen="http://v8.1c.ru/8.3/xcf/enums" xmlns:xpr="http://v8.1c.ru/8.3/xcf/predef" xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="2.6">
	<ExternalDataProcessor uuid="{object}">
		<InternalInfo>
			<xr:ContainedObject>
				<xr:ClassId>{class_id}</xr:ClassId>
				<xr:ObjectId>{contained}</xr:ObjectId>
			</xr:ContainedObject>
			<xr:GeneratedType name="ExternalDataProcessorObject.{name}" category="Object">
				<xr:TypeId>{type}</xr:TypeId>
				<xr:ValueId>{value}</xr:ValueId>
			</xr:GeneratedType>
		</InternalInfo>
		<Properties>
			<Name>{name}</Name>
			<Synonym>
				<v8:item>
					<v8:lang>ru</v8:lang>
					<v8:content>Выгрузка данных для BeeOne</v8:content>
				</v8:item>
				<v8:item>
					<v8:lang>uk</v8:lang>
					<v8:content>Вивантаження даних для BeeOne</v8:content>
				</v8:item>
			</Synonym>
			<Comment>Повне вивантаження бази й обмін змінами з BeeOne (connectors/onec)</Comment>
			<DefaultForm/>
			<AuxiliaryForm/>
		</Properties>
		<ChildObjects/>
	</ExternalDataProcessor>
</MetaDataObject>
"""


def main(out):
	os.makedirs(os.path.join(out, NAME, "Ext"), exist_ok=True)
	with open(os.path.join(out, NAME + ".xml"), "w", encoding="utf-8-sig", newline="\r\n") as f:
		f.write(XML.format(name=NAME, class_id=CLASS_ID, **IDS))
	module = open(os.path.join(SRC, "МодульОбъекта.bsl"), encoding="utf-8-sig").read()
	with open(os.path.join(out, NAME, "Ext", "ObjectModule.bsl"), "w", encoding="utf-8-sig", newline="\r\n") as f:
		f.write(module)


if __name__ == "__main__":
	main(sys.argv[1])
