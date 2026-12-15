# JSON 기반 바이너리 페이로드 읽기

[protocol.json](../scripts/protocol.json)은 데이터 배치, [vector.json](../scripts/vector.json)은 입력 HEX와 기대 결과를 정의한다. 다른 언어로 구현할 때도 이 두 파일을 그대로 사용한다. [decoder.py](../scripts/decoder.py)는 외부 패키지 없는 Python 3 참조 구현이다.

## 사용 순서

1. 시작할 때 JSON을 읽어 최상위 키마다 필드 위치와 최소 길이를 계산해 저장한다. 키는 임의의 문자열이다.
2. 수신부에서 프레임을 조립하고 길이·CRC·주소 등을 검증한 다음 헤더를 제외한 payload와 해당 키를 선택한다.
3. 저장한 배치로 값을 읽고 필드에 명시한 배율과 보정은 디코더에서 처리하고 단위와 알람 의미는 호출자가 표시한다.

```python
# 스킬의 scripts/에서 사용하는 호출 예시. 기존 앱 파일 수정 없이 실행한다.
import json
from pathlib import Path
from decoder import load, decode

layouts = load("protocol.json")
vector = json.loads(Path("vector.json").read_text(encoding="utf-8"))
values = decode(layouts[vector["layout"]], bytes.fromhex(vector["hex"]))
status = next(v for v in values if v["path"] == ["unit", "status"])
print(status["value"], status["bits"]["mode"])  # 267 5
print(json.dumps(values, ensure_ascii=False, indent=2))
```

실제 사용 시 load에는 사용자가 제공한 정의 파일 경로를 전달하고, 수신부에서 선택한 키와 payload를 사용한다. 기본 인코딩은 UTF-8이며 다른 인코딩은 decode의 encoding 인자로 지정한다.

## vector.json 처리 결과

sample의 49바이트를 읽으면 15개 필드 중 13개가 반환된다. 표의 오프셋은 0부터 시작하며 두 reserved 행은 건너뛴 위치를 보여준다.

| 오프셋 | 입력 HEX | path | type | value | bits 또는 raw |
|---|---|---|---|---|---|
| 0 | `01` | flags | uint | `1` | `{"ready": true, "busy": false}` |
| 1–2 | `FF 9C` | unit/sensor/temperature | int | `-100` |  |
| 3 | `AA` | 경로 없음 | reserved | 결과 제외 |  |
| 4 | `7F` | unit/legacyMode | reserved | 결과 제외 |  |
| 5–6 | `01 0B` | unit/status | uint | `267` | `{"alarm": true, "mode": 5}` |
| 7–10 | `41 42 00 43` | label | string | `"AB"` |  |
| 11–12 | `00 FF` | raw | bytes | `[0, 255]` |  |
| 13 | `02` | ready | bool | `true` |  |
| 14–21 | `FF FF FF FF FF FF FF FF` | counter | uint | `18446744073709551615` |  |
| 22–29 | `80 00 00 00 00 00 00 00` | minimum | int | `-9223372036854775808` |  |
| 30–33 | `00 00 C0 3F` | ratio | float | `1.5` |  |
| 34–41 | `C0 02 00 00 00 00 00 00` | measurement | double | `-2.25` |  |
| 42–43 | `00 12` | serial | bcd | `"0012"` |  |
| 44–45 | `02 BC` | temperature | int | `30.0` | raw = 700 |
| 46–48 | `B0 A1 00` | label | string | `"가"` |  |

두 label은 수신 순서대로 유지된다. counter와 minimum은 파서에서 정수로 반환하며 vector.json의 expected에서는 정밀도 보존을 위해 문자열로 기록한다.

## 배치 규칙

최상위 객체의 각 값은 비어 있지 않은 필드 배열이다. **배열 순서가 전송 순서**다. JSON 객체의 속성 순서는 사용하지 않는다.

- `path`는 비어 있지 않은 문자열 배열이다. 한 단계부터 임의 깊이까지 허용한다. 예를 들어 `["temperature"]` 또는 `["rack","unit","sensor","temperature"]`를 쓴다. 경로 자체는 바이트를 차지하지 않는다.
- 필드 경로는 `path`로만 지정한다. 각 요소에는 공백이 아닌 문자가 있어야 한다. `reserved`만 경로를 생략할 수 있으며, 경로를 지정하면 같은 규칙을 적용한다.
- `type`은 전송 형식이고 `byte`는 고정 폭이다. 정의되지 않은 타입이나 잘못된 폭은 시작 시 거부한다. 결과는 path, type, value, bits를 가진 순서 있는 목록이다. 동일 경로가 여러 번 나오면 순번으로 구분한다.
- 모든 필드는 먼저 `byte`로 1바이트 이상 할당한다. 다음 필드의 시작 위치는 이전 필드의 시작 위치에 해당 필드의 byte를 더한 값이다. `byte: 0`은 거부한다.
- 한 바이트를 공유하는 플래그는 `uint` 또는 `bytes` 필드의 `bits`에 정의한다. 예제의 첫 바이트는 `flags`에 할당하고 bit 0에서 ready, bit 1에서 busy를 읽는다. 다음 temperature는 바이트 1부터 시작한다.
- `reserved`는 양의 폭만큼 이동하며 bits를 포함해 값은 읽지 않는다. 예제에서 경로 없는 AA와 경로가 unit/legacyMode인 7F를 각각 1바이트씩 건너뛴다. 두 필드 모두 결과에서 제외하고 오프셋 5부터 unit/status의 01 0B를 읽는다. payload가 짧으면 전체를 거부하고 끝의 추가 바이트는 무시한다. 중간 위치가 달라지는 경우 별도 배치가 필요하다.

## 지원 데이터 타입

| type | byte | 읽는 방법 |
|---|---:|---|
| int | 1~8 | 2의 보수 부호 있는 정수 |
| uint | 1~8 | 부호 없는 정수 |
| float | 4 | IEEE 754 binary32 |
| double | 8 | IEEE 754 binary64 |
| bool | 1 | 0은 false, 나머지는 true |
| bcd | 1 이상 | 상위 4비트부터 십진 숫자로 읽어 선행 0을 보존한 문자열로 반환 |
| string | 1 이상 | 첫 NUL 전까지 지정 인코딩으로 읽기 |
| bytes | 1 이상 | 수신 순서의 바이트 배열 |
| reserved | 1 이상 | 폭만 소비하고 결과 생략 |

- float은 IEEE 754 binary32 4바이트, double은 binary64 8바이트다. NaN과 무한대는 거부한다.
- bcd는 부호 없는 packed BCD다. 각 바이트의 상위 4비트부터 한 자리씩 읽는다. 00 12는 문자열 "0012"로 보존한다. A~F는 거부한다.

## 필드별 읽기 설정

필요한 키만 `type`, `byte`와 같은 위치에 쓴다. 설정은 해당 필드에만 적용하며 다음 필드의 시작 위치는 항상 `byte`만큼 이동한다.

| 키 | 적용 타입 | 생략 시 | 사용하는 경우 |
|---|---|---|---|
| `endian` | int, uint, float, double | `"big"` | 장비가 낮은 자리의 바이트부터 보내면 `"little"` |
| `scale` | int, uint, float, double | 1 | 원본 한 단위가 실제 값에서 차지하는 크기를 곱할 때 |
| `offset` | int, uint, float, double | 0 | 배율 적용 후 기준값을 더하거나 뺄 때 |
| `encoding` | string | 호출자가 지정한 인코딩, 미지정 시 `"utf-8"` | 장비가 문자열을 기록한 문자셋을 지정할 때 |
| `bits` | uint, bytes | 빈 결과 | 수신 바이트에서 플래그나 여러 비트를 추출할 때 |

### 숫자 읽기와 단위 변환

```jsonc
// scripts/protocol.json의 sample 배열에 있는 필드 발췌. 실제 JSON에는 주석을 넣지 않는다.
{"path":["temperature"], "type":"int", "byte":2, "scale":0.1, "offset":-40}
```

1. **바이트 순서**를 적용하고 타입에 따라 부호까지 해석한다. 위 필드에서 `02 BC`는 big 순서로 700이다. 장비가 같은 값을 `BC 02`로 보내면 `"endian":"little"`을 지정한다. 순서는 필드 내부에만 적용한다.
2. **배율**을 곱한다. 장비가 0.1도 단위로 기록하므로 700 × 0.1 = 70.0이다.
3. **기준값**을 더한다. 원본 0이 −40도에 해당하므로 70.0 + (−40) = 30.0이다. 결과의 `raw`는 700, `value`는 30.0이다. 화면에서는 단위만 붙인다.

같은 입력 `02 BC`에 대해 설정에 따라 반환되는 값은 다음과 같다.

| 필드에 추가한 설정 | raw | value |
|---|---:|---:|
| 없음 | 키 생략 | 700 |
| `"scale": 0.1` | 700 | 70.0 |
| `"offset": -40` | 700 | 660 |
| `"scale": 0.1, "offset": -40` | 700 | 30.0 |

계산식은 `value = raw × scale + offset`이다. 두 키에는 유한한 JSON 숫자를 쓴다. 문자열 `"0.1"`과 불리언은 거부한다. 배율 0도 유효하며 이때 결과는 항상 offset이다. 정수 필드도 변환 결과는 소수가 될 수 있으므로 이식할 때 정수로 잘라내지 않는다. 소수의 반올림은 표시 단계에서 처리한다.

`offset`은 숫자 보정에만 쓰인다. 비트 추출의 `byteOffset`은 필드 안에서 수신한 바이트의 위치다. `bits`는 endian으로 순서를 바꾸거나 배율을 적용하기 전의 바이트에서 직접 읽는다.

### 문자열 인코딩과 길이

```jsonc
// scripts/protocol.json의 sample 배열 마지막 필드 발췌. 실제 JSON에는 주석을 넣지 않는다.
{"path":["label"], "type":"string", "byte":3, "encoding":"cp949"}
```

`byte`는 바이트 수다. 같은 한 글자도 인코딩에 따라 필요한 공간이 다르다. 필드의 encoding이 호출자의 기본 인코딩보다 우선한다.

| encoding | 입력 HEX | 결과 | 소비한 바이트 |
|---|---|---|---:|
| `ascii` | `41 42 00 43` | `"AB"` | 4 |
| `utf-8` | `EA B0 80` | `"가"` | 3 |
| `cp949` | `B0 A1 00` | `"가"` | 3 |

첫 `00` 앞까지만 읽고 나머지 공간은 건너뛴다. 첫 바이트가 `00`이면 빈 문자열이며, `00`이 없으면 필드 전체를 읽는다. 예를 들어 UTF-8의 `EA B0 80`을 2바이트로 잘라 읽으면 문자 하나가 완성되지 않아 디코딩에 실패한다. 다음 필드의 바이트를 가져와 채우지 않는다.

참조 파서는 지원하지 않는 필드 인코딩이나 타입에 맞지 않는 설정을 정의 로딩 시 거부한다. 실제 바이트가 지정한 인코딩에 맞지 않으면 해당 payload 처리를 중단한다. 원본을 그대로 보관해야 하는 필드는 `bytes`로 정의한다.

## 언어별 타입 선택

정수 열의 괄호는 바이트 폭이다. reserved는 결과 타입이 없다. C와 C++에서는 실수의 폭과 IEEE 754 지원을 확인한다.

| 언어 | uint / int (1~4) | uint / int (5~8) | float / double | bool | bytes | string / bcd | path |
|---|---|---|---|---|---|---|---|
| Dart | `int` / `int` | BigInt / BigInt | double / double | `bool` | `Uint8List` | `String` | `List<String>` |
| Kotlin | `Long` / `Int` | ULong / Long | Float / Double | `Boolean` | `ByteArray` | `String` | `List<String>` |
| Java | `long` / `int` | BigInteger / long | float / double | `boolean` | `byte[]` | `String` | `String[]` |
| Swift | `UInt32` / `Int32` | UInt64 / Int64 | Float / Double | `Bool` | `Data` | `String` | `[String]` |
| TypeScript | `number` / `number` | bigint / bigint | number / number | `boolean` | `Uint8Array` | `string` | `string[]` |
| Python | `int` / `int` | int / int | float / float | `bool` | bytes 또는 list[int] | `str` | `list[str]` |
| C | `uint32_t` / `int32_t` | uint64_t / int64_t | float / double (IEEE 폭 확인) | `bool` | uint8_t * 및 길이 | char * 및 길이 | 문자열 배열 및 개수 |
| C++ | `std::uint32_t` / `std::int32_t` | uint64_t / int64_t | float / double (IEEE 폭 확인) | `bool` | `std::vector<std::uint8_t>` | `std::string` | `std::vector<std::string>` |
| C# | `uint` / `int` | ulong / long | float / double | `bool` | `byte[]` | `string` | `string[]` |
| Rust | `u32` / `i32` | u64 / i64 | f32 / f64 | `bool` | `Vec<u8>` | `String` | `Vec<String>` |

bool의 폭은 정확히 1바이트이며 bytes와 string은 최소 1바이트다. path는 필드 경로를 나타내며 전송 공간을 차지하지 않는다. C는 C99 이상의 stdint.h와 stdbool.h를 사용한다. 표에서 C와 C++의 문자열은 UTF-8 기준이다.

JVM의 Byte는 읽을 때 255와 AND해 0~255로 변환한다. JavaScript의 부호 있는 32비트 시프트로 uint를 누적하면 최상위 비트가 손실될 수 있으므로 `u = u * 256 + byte`로 누적한다. 고정 폭 언어는 중간 계산에 충분히 넓은 타입을 사용한다. JSON 결과 비교 시 bytes는 0~255 정수 배열로 변환한다. 1바이트 bool은 0만 false다. string은 첫 NUL 앞까지만 디코딩하고 다음 필드는 원래 폭 뒤에서 시작한다.

경로 깊이와 필드 수는 JSON 배열 길이로 결정한다. C에서는 타입 태그와 union, C++에서는 std::variant, C#에서는 타입별 record, Rust에서는 값을 담는 enum으로 서로 다른 결과를 한 목록에 보관할 수 있다. 메모리가 제한된 C 장치에서는 PC에서 JSON을 미리 해석해 오프셋·폭·비트 위치를 상수 테이블로 내보내는 방법도 있다.

패킷을 구조체나 비트 필드로 직접 캐스팅하면 패딩·바이트 순서·비트 배치가 달라질 수 있다. 먼저 offset이 입력 길이 이하인지 확인하고, width가 입력 길이에서 offset을 뺀 값 이하인지 검사한다. 3바이트 정수도 같은 방식으로 읽고, 부호 변환은 64비트 정수로 계산한 뒤 결과 타입으로 변환한다. 예를 들어 FF FF 9C는 uint로 16777116, int로 -100이다.

수신 버퍼를 재사용한다면 다음 수신 전에 보관할 데이터를 복사한다. C 문자열은 필드 안에서만 NUL을 찾고, C 문자열 함수에 넘길 때는 끝에 NUL을 넣을 공간을 따로 확보한다. C#에서 byte[]를 JSON으로 비교할 때는 Base64 대신 정수 배열로 변환한다.

정수는 부동소수점을 거치지 않고 읽는다. 8바이트 부호 변환에는 해당 언어의 signed 읽기 또는 임의 정밀도 연산을 사용한다. 64비트 변수에서 64비트 시프트를 하지 않는다. 공통 벡터의 JSON 비교에 한해 절댓값이 2^53 이상인 정수는 10진 문자열로 표현한다. 파서 내부에는 정수로 유지한다.

## 바이트 내부 비트

uint와 bytes에 선택적으로 비어 있지 않은 bits 배열을 둔다. 원본 value와 별도로 해석하며 추가 공간을 소비하지 않는다. byteOffset은 필드 시작에서 센 0 기반 바이트 위치, bitOffset은 해당 바이트의 LSB가 0인 위치다. bitLength의 기본값은 1이다. 이름 중복, 영역 중첩, 바이트 경계 초과는 거부한다.

`(payload[fieldOffset + byteOffset] >> bitOffset) & ((1 << bitLength) - 1)`

길이 1은 bool, 2~8은 부호 없는 정수다. 예제의 01 0B는 정수 267이다. 두 번째 바이트 0B에서 bit 0은 true, bit 1~3은 5다.

## 이식 확인

```bash
# 실행 위치 스킬의 scripts/ 에서 참조 구현과 경계 조건을 검사한다.
python3 -B check.py
```

다른 언어에서는 vector.json의 hex를 바이트로 바꾸고 layout으로 정의를 선택한다. expected와 필드 순서, 경로, 값과 타입을 비교한다. 숫자 1과 true도 구분한다. [check.py](../scripts/check.py)에 폭 0인 bool 거부, uint32 최댓값, 중첩 비트, 길이 부족 등의 사례가 있다.
