# kite-crypt and its PAM module. `make test` builds the one that can be stopped at
# every step and works in a folder (KITE_CRYPT_ROOT): never installed.
CC ?= cc
CFLAGS ?= -O2 -g
WARN = -std=gnu17 -Wall -Wextra -Wshadow -Wformat=2 -Werror
HARD = -fstack-protector-strong -D_FORTIFY_SOURCE=2 -fPIE -ftrivial-auto-var-init=zero
SRC = src/util.c src/secret.c src/keyfile.c src/home.c src/tries.c src/wait.c src/ops.c src/main.c
O ?= out

all: $(O)/kite-crypt $(O)/pam_kite_crypt.so
test: $(O)/kite-crypt-test

$(O)/kite-crypt: $(SRC) src/kite-crypt.h
	@mkdir -p $(O)
	$(CC) $(WARN) $(HARD) $(CFLAGS) -o $@ $(SRC) -pie -Wl,-z,relro,-z,now -lcrypto
$(O)/kite-crypt-test: $(SRC) src/kite-crypt.h
	@mkdir -p $(O)
	$(CC) $(WARN) -DKITE_TEST -fsanitize=address,undefined -fno-sanitize-recover=all $(CFLAGS) -o $@ $(SRC) -lcrypto
$(O)/pam_kite_crypt.so: src/pam_kite_crypt.c src/kite-crypt.h
	@mkdir -p $(O)
	$(CC) $(WARN) $(HARD) $(CFLAGS) -fPIC -shared -o $@ src/pam_kite_crypt.c -Wl,-z,relro,-z,now,-z,defs -lpam
clean:
	rm -rf $(O)
.PHONY: all test clean
